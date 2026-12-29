"""DOC: pc_signals#readings"""
from contextlib import closing, ExitStack
import ctypes as C
from http.client import HTTPConnection, HTTPException
import ntpath
import os
from pathlib import Path
import re
import threading
import time
from uuid import UUID


STATES = {
    'display': ('on', 'off', 'locked'),
    'audio': ('playing', 'silent'),
    'fullscreen': ('yes', 'no'),
    'gaming': ('yes', 'no'),
    'den_tv': ('running', 'stopped'),
}
PTR, DWORD, LONG = C.c_void_p, C.c_uint32, C.c_int32
WINCALL = getattr(C, 'WINFUNCTYPE', C.CFUNCTYPE)
GUID = C.c_ubyte * 16
SESSION_DISPLAY = GUID.from_buffer_copy(UUID('2b84c20e-ad23-4ddf-93db-05ffbd7efca5').bytes_le)


def _api(dll, name, result, *args):
    fn = getattr(C.windll, dll)[name]
    fn.restype, fn.argtypes = result, args
    return fn


# DOC: pc_signals#display
class _SessionPrefix(C.Structure):
    # WTSINFOEXW starts with Level and an eight-byte aligned level-one union.
    _fields_ = [('level', DWORD), ('id_and_state', C.c_uint64), ('flags', DWORD)]


def _locked():
    query = _api('wtsapi32', 'WTSQuerySessionInformationW', LONG, PTR, DWORD, DWORD, PTR, PTR)
    free = _api('wtsapi32', 'WTSFreeMemory', None, PTR)
    data, size = PTR(), DWORD()
    if query(None, 0xffffffff, 25, C.byref(data), C.byref(size)) and data:
        try:
            if size.value >= C.sizeof(_SessionPrefix):
                session = _SessionPrefix.from_address(data.value)
                if session.level == 1 and session.flags in (0, 1):
                    return session.flags == 0
        finally:
            free(data)


class _Setting(C.Structure):
    _fields_ = [('guid', GUID), ('length', DWORD), ('value', DWORD)]


_Notify = WINCALL(DWORD, PTR, DWORD, PTR)


class _Subscription(C.Structure):
    _fields_ = [('callback', _Notify), ('context', PTR)]


_pending = None


def _display():
    global _pending
    locked = _locked()
    if locked is None or locked:
        return 'locked' if locked else None
    register = _api('powrprof', 'PowerSettingRegisterNotification', DWORD, PTR, DWORD, PTR, PTR)
    unregister = _api('powrprof', 'PowerSettingUnregisterNotification', DWORD, PTR)
    if _pending is not None:
        if unregister(_pending[0]):
            return None
        _pending = None
    received, handle, value = threading.Event(), PTR(), None

    def notify(context, kind, data):
        nonlocal value
        if kind == 0x8013 and data:
            setting = _Setting.from_address(data)
            if bytes(setting.guid) == bytes(SESSION_DISPLAY) and setting.length == 4:
                value = {0: 'off', 1: 'on', 2: 'on'}.get(setting.value)
                received.set()
        return 0

    subscription = _Subscription(_Notify(notify))
    # Keep the callback alive if Windows cannot unregister it immediately.
    _pending = handle, subscription
    try:
        if not register(C.byref(SESSION_DISPLAY), 2, C.byref(subscription), C.byref(handle)):
            received.wait(0.5)
    finally:
        if not handle or not unregister(handle):
            _pending = None
    return value


# DOC: pc_signals#audio
def _method(interface, index, *types):
    vtable = C.cast(interface, C.POINTER(C.POINTER(PTR))).contents
    return WINCALL(LONG, PTR, *types)(vtable[index])


def _meter(stack):
    init = _api('ole32', 'CoInitializeEx', LONG, PTR, DWORD)
    cleanup = _api('ole32', 'CoUninitialize', None)
    create = _api('ole32', 'CoCreateInstance', LONG, PTR, PTR, DWORD, PTR, PTR)
    status = init(None, 2)
    if status >= 0:
        stack.callback(cleanup)
    elif status != -2147417850:  # RPC_E_CHANGED_MODE means COM was already initialized.
        return None
    clsid = UUID('bcde0395-e52f-467c-8e3d-c4579291692e').bytes_le
    iid = UUID('a95664d2-9614-4f35-a746-de8db63617e6').bytes_le
    meter_id = UUID('c02216f6-8c67-4b5b-9d00-d008e73e0064').bytes_le
    enumerator, device, meter = PTR(), PTR(), PTR()
    if create(clsid, None, 1, iid, C.byref(enumerator)) < 0 or not enumerator:
        return None
    stack.callback(_method(enumerator, 2), enumerator)
    default_endpoint = _method(enumerator, 4, DWORD, DWORD, PTR)
    if default_endpoint(enumerator, 0, 1, C.byref(device)) < 0 or not device:
        return None
    stack.callback(_method(device, 2), device)
    activate = _method(device, 3, PTR, DWORD, PTR, PTR)
    if activate(device, meter_id, 1, None, C.byref(meter)) < 0 or not meter:
        return None
    stack.callback(_method(meter, 2), meter)
    return meter


def _audio():
    with ExitStack() as stack:
        meter = _meter(stack)
        if not meter:
            return None
        peak, read = C.c_float(), _method(meter, 3, PTR)
        for i in range(9):
            if i:
                time.sleep(0.025)
            if read(meter, C.byref(peak)) < 0 or not 0 <= peak.value <= 1:
                return None
            if peak.value >= 0.001:
                return 'playing'
        return 'silent'


# DOC: pc_signals#foreground
class _Rect(C.Structure):
    _fields_ = [(key, LONG) for key in ('left', 'top', 'right', 'bottom')]


class _Point(C.Structure):
    _fields_ = [('x', LONG), ('y', LONG)]


class _Monitor(C.Structure):
    _fields_ = [('size', DWORD), ('bounds', _Rect), ('work', _Rect), ('flags', DWORD)]


def _fullscreen(hwnd):
    if hwnd in (_api('user32', 'GetDesktopWindow', PTR)(), _api('user32', 'GetShellWindow', PTR)()):
        return 'no'
    monitor = _api('user32', 'MonitorFromWindow', PTR, PTR, DWORD)(hwnd, 0)
    info, area, top = _Monitor(C.sizeof(_Monitor)), _Rect(), _Point()
    if (not monitor or not _api('user32', 'GetMonitorInfoW', LONG, PTR, PTR)(monitor, C.byref(info))
            or not _api('user32', 'GetClientRect', LONG, PTR, PTR)(hwnd, C.byref(area))
            or not _api('user32', 'ClientToScreen', LONG, PTR, PTR)(hwnd, C.byref(top))):
        return None
    b = info.bounds
    delta = (top.x - b.left, top.y - b.top, top.x + area.right - b.right,
             top.y + area.bottom - b.bottom)
    return 'yes' if all(abs(value) <= 1 for value in delta) else 'no'


def game_path():
    home = os.environ.get('LOCALAPPDATA', '')
    if not Path(home).is_absolute() or home.startswith(('\\\\', '//')):
        raise ValueError('Local application data is unavailable.')
    return Path(home) / 'Den' / 'games.txt'


def _games():
    with game_path().open('rb') as games:
        raw = games.read(16385)
    if len(raw) > 16384:
        return set()
    names = set()
    for line in raw.decode('utf-8-sig').splitlines():
        name = line.strip().casefold()
        if not name or name.startswith('#'):
            continue
        if not re.fullmatch(r'[^\\/:*?"<>|\x00-\x1f]{1,251}\.exe', name):
            return set()
        names.add(name)
    return names


def _gaming(hwnd):
    games = _games()
    if not games:
        return None
    pid = DWORD()
    owner = _api('user32', 'GetWindowThreadProcessId', DWORD, PTR, PTR)
    if not owner(hwnd, C.byref(pid)) or not pid.value:
        return None
    close = _api('kernel32', 'CloseHandle', LONG, PTR)
    process = _api('kernel32', 'OpenProcess', PTR, DWORD, LONG, DWORD)(0x1000, 0, pid)
    if process:
        try:
            path = C.create_unicode_buffer(32768)
            size = DWORD(len(path))
            query = _api('kernel32', 'QueryFullProcessImageNameW', LONG, PTR, DWORD, PTR, PTR)
            if query(process, 0, path, C.byref(size)) and path.value:
                return 'yes' if ntpath.basename(path.value).casefold() in games else 'no'
        finally:
            close(process)


def _foreground(fields, probe):
    current = _api('user32', 'GetForegroundWindow', PTR)
    hwnd = current()
    if not hwnd:
        return {}
    probes = {'fullscreen': _fullscreen, 'gaming': _gaming}
    values = {k: probe(k, fn, hwnd) for k, fn in probes.items() if k in fields}
    return values if current() == hwnd else {}


# DOC: pc_signals#station
def _station(port):
    try:
        with closing(HTTPConnection('127.0.0.1', port, timeout=2.5)) as client:
            client.request('GET', '/')
            with client.getresponse() as response:
                if response.status == 200 and response.headers.get_content_type() == 'text/html':
                    head = response.read(1024)
                    if b'<title>Den TV' in head and b'src="/player.js"' in head:
                        return True
    except ConnectionRefusedError:
        return False


def _den_tv():
    failed, refused = None, 0
    for port in (8765, 18765):
        try:
            status = _station(port)
        except (OSError, HTTPException, ValueError) as exc:
            failed = exc
            continue
        if status:
            return 'running'
        if status is False:
            refused += 1
    if failed:
        raise failed
    if refused == 2:
        return 'stopped'


def sample(fields, diagnostic=None):
    values, elapsed, errors = {}, {}, {}

    def probe(key, fn, *args):
        start = time.monotonic()
        try:
            return fn(*args)
        except (OSError, ValueError, AttributeError, C.ArgumentError, HTTPException) as error:
            errors[key] = type(error).__name__
        finally:
            elapsed[key] = time.monotonic() - start

    if 'fullscreen' in fields or 'gaming' in fields:
        values.update(probe('foreground', _foreground, fields, probe) or {})
    for key, fn in [('display', _display), ('audio', _audio), ('den_tv', _den_tv)]:
        if key in fields:
            values[key] = probe(key, fn)
    clean = {k: v for k, v in values.items() if k in fields and k in STATES and v in STATES[k]}
    if diagnostic:
        for key in STATES:
            if key in fields:
                diagnostic(key, elapsed.get(key, elapsed.get('foreground', 0)), key in clean,
                           errors.get(key, errors.get('foreground', '')))
    return clean
