"""DOC: camera_capture#capture"""
import atexit
from collections import Counter
from contextlib import contextmanager
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time

import numpy as np


WIDTH = 480
MAX_HEIGHT = 1200
LIST_LIMIT = 256 * 1024
LIST_SECONDS = 6
FIRST_SECONDS = 10
STALL_SECONDS = 4
WARMUP_FRAMES = 2
DEVICE = re.compile(r'\[(?:in#[0-9]+|dshow) @ [^\]]+\]\s+"([^"]+)"\s+\(video\)')
UNAVAILABLE = 'Camera unavailable. Check the selection and camera permissions.'
STALLED = 'Camera stalled. Reconnect it or close other camera apps.'
ENDED = 'Camera stopped sending video. Reconnect it and try again.'


def _valid_exe(path):
    if not isinstance(path, (str, Path)):
        return False
    path = Path(path)
    return (path.is_absolute() and not str(path).startswith(('\\\\', '//'))
            and (os.name != 'nt' or path.suffix.lower() == '.exe') and path.is_file())


def project_root():
    source = Path(__file__).resolve().parents[1]
    local, drive = os.environ.get('LOCALAPPDATA'), os.environ.get('OneDrive')
    if local and source == Path(local) / 'Den' / 'CameraTools':
        if not drive or not Path(drive).is_absolute() or drive.startswith(('\\\\', '//')):
            raise ValueError('Check the local OneDrive folder and try again.')
        return Path(drive) / 'projects' / 'infonet'
    return source


def find_ffmpeg():
    bundled = project_root().parent / 'audio_recorder' / 'bin' / 'ffmpeg.exe'
    if _valid_exe(bundled):
        return bundled
    alternate = shutil.which('ffmpeg')
    if alternate and _valid_exe(Path(alternate).absolute()):
        return Path(alternate).absolute()
    raise ValueError('Install FFmpeg or use the local recorder’s bundled copy.')


def _valid_name(name):
    return (isinstance(name, str) and 1 <= len(name) <= 256 and name.strip() == name
            and name.isprintable() and not any(c in name for c in ':"=\ufffd'))


def _names(raw):
    names = []
    for line in raw.decode('utf-8', errors='replace').splitlines():
        match = DEVICE.fullmatch(line.strip())
        if match and _valid_name(match[1]):
            names.append(match[1])
    unique = [name for name, count in Counter(names).items() if count == 1]
    if not unique:
        raise ValueError('No uniquely named video camera found. Check the camera and refresh.')
    return unique


def _kill(proc):
    try:
        if proc.poll() is None:
            proc.kill()
    except OSError:
        pass


@contextmanager
def _process(exe, args, owner, listing=False):
    if not _valid_exe(exe):
        raise ValueError('Choose a local FFmpeg executable.')
    if owner and owner._stop.is_set():
        raise InterruptedError()
    env = os.environ.copy()
    env.pop('FFREPORT', None)
    env.pop('AV_LOG_FORCE_COLOR', None)
    env['AV_LOG_FORCE_NOCOLOR'] = '1'
    proc = subprocess.Popen(
        [str(exe), '-nostdin', '-nostats', '-hide_banner', *args],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, env=env,
        stderr=subprocess.STDOUT if listing else subprocess.DEVNULL,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
    )
    try:
        if owner:
            with owner._lock:
                if owner._stop.is_set():
                    raise InterruptedError()
                owner._process = proc
        yield proc
    finally:
        _kill(proc)
        try:
            proc.wait(timeout=1)
        except (OSError, subprocess.TimeoutExpired):
            _kill(proc)
        proc.stdout.close()
        if owner:
            with owner._lock:
                owner._process = None


def _list(exe, owner):
    args = ['-loglevel', 'info', '-list_devices', 'true', '-f', 'dshow', '-i', 'dummy']
    expired = threading.Event()
    try:
        with _process(exe, args, owner, listing=True) as proc:
            def timeout():
                expired.set()
                _kill(proc)

            timer = threading.Timer(LIST_SECONDS, timeout)
            timer.daemon = True
            timer.start()
            try:
                raw = proc.stdout.read(LIST_LIMIT + 1)
                if len(raw) > LIST_LIMIT or expired.is_set():
                    raise ValueError('Could not read the camera list. Try refreshing.')
            finally:
                timer.cancel()
    except (OSError, subprocess.SubprocessError):
        raise ValueError('Could not start FFmpeg to check cameras.') from None
    return _names(raw)


def devices(exe):
    return _list(exe, None)


def _capture_args(name):
    return [
        '-loglevel', 'error', '-protocol_whitelist', 'pipe', '-threads', '1',
        '-rtbufsize', '32M', '-f', 'dshow', '-i', 'video=' + name,
        '-map', '0:v:0', '-an', '-sn', '-dn', '-filter_threads', '1',
        '-vf', f'fps=2,scale={WIDTH}:round({WIDTH}/dar):flags=bilinear,setsar=1,format=gray',
        '-c:v', 'pgm', '-threads', '1', '-flush_packets', '1', '-f', 'image2pipe', 'pipe:1',
    ]


def _frame(stream):
    magic = stream.readline(8)
    if not magic:
        raise EOFError()
    size = re.fullmatch(rb'480 ([1-9][0-9]{0,3})\n', stream.readline(24))
    if magic != b'P5\n' or not size or int(size[1]) > MAX_HEIGHT or stream.readline(8) != b'255\n':
        raise ValueError('Invalid preview frame.')
    height = int(size[1])
    raw = stream.read(WIDTH * height)
    if len(raw) != WIDTH * height:
        raise EOFError()
    return np.frombuffer(raw, np.uint8).reshape(height, WIDTH)


class Camera:
    def __init__(self, exe, name):
        if not _valid_exe(exe) or not _valid_name(name):
            raise ValueError('Choose a local FFmpeg executable and one camera from the list.')
        self._exe = Path(exe)
        self._name = name
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = self._process = self._latest = None
        self._deadline = 0.
        self.error = ''

    def start(self):
        with self._lock:
            if self._thread or self._stop.is_set():
                raise ValueError('Create a new camera session to restart.')
            self._thread = threading.Thread(target=self._run, name='Den camera', daemon=True)
            atexit.register(self.close)
            try:
                self._thread.start()
            except RuntimeError:
                atexit.unregister(self.close)
                self._thread = None
                self._stop.set()
                raise ValueError('Could not start the camera preview.') from None

    def latest(self):
        with self._lock:
            return self._latest

    def close(self):
        self._finish('')
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout=1.5)
        atexit.unregister(self.close)

    def _finish(self, reason):
        with self._lock:
            if not self._stop.is_set():
                self.error = reason
            self._stop.set()
            self._latest = None
            proc = self._process
        if proc is not None:
            _kill(proc)

    def _watch(self):
        while not self._stop.wait(.2):
            with self._lock:
                expired = time.monotonic() >= self._deadline
            if expired:
                self._finish(STALLED)
                return

    def _run(self):
        reason = UNAVAILABLE
        try:
            if self._name not in _list(self._exe, self) or self._stop.is_set():
                return
            with _process(self._exe, _capture_args(self._name), self) as proc:
                self._deadline = time.monotonic() + FIRST_SECONDS
                threading.Thread(target=self._watch, name='Den camera timeout', daemon=True).start()
                remaining = WARMUP_FRAMES
                while not self._stop.is_set():
                    image = _frame(proc.stdout)
                    now = time.monotonic()
                    with self._lock:
                        if self._stop.is_set():
                            return
                        self._deadline = now + STALL_SECONDS
                        if remaining:
                            remaining -= 1
                        else:
                            self._latest = (now, image)
                            reason = ENDED
        except (OSError, EOFError, ValueError, RuntimeError, subprocess.SubprocessError):
            pass
        finally:
            self._finish(reason)
            atexit.unregister(self.close)
