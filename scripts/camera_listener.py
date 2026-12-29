"""DOC: camera_listener#running"""
import argparse
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
import threading
import time

if __package__:
    from . import camera_capture, den_agent
    from .desk_sensor import Sensor
else:
    import camera_capture
    import den_agent
    from desk_sensor import Sensor


MAX_AGE = 2.0
STEPS = {'clear': 7, 'occupied': 3, 'dark': 2, 'bright': 2}
DEFAULTS = {
    'Desktop': ((.70, .32, .95, .71), (.24, .57, .66, .99)),
    'Laptop': ((.05, .30, .31, .64), (.27, .37, .65, .98)),
}


def private_origin():
    try:
        path = camera_capture.project_root() / 'deploy' / 'live-url.txt'
        url = path.read_text(encoding='utf-8-sig').strip().rstrip('/')
        if url.startswith('https://') and url.endswith('.ts.net'):
            return den_agent.origin_value(url)
    except (OSError, ValueError, argparse.ArgumentTypeError):
        pass
    raise ValueError('Check the private Den address in deploy/live-url.txt.')


def rectangle(bounds):
    if (not isinstance(bounds, (list, tuple)) or len(bounds) != 4
            or any(type(v) not in (int, float) or not 0 <= v <= 1 for v in bounds)):
        raise ValueError('Choose a box entirely inside the preview.')
    x0, y0, x1, y1 = bounds
    if x1 - x0 < .12 or y1 - y0 < .12:
        raise ValueError('Draw a larger box, at least 12% of the view in each direction.')
    return tuple(bounds)


def profile_path(name):
    user = os.environ.get('LOCALAPPDATA')
    if not user or not Path(user).is_absolute() or user.startswith(('\\\\', '//')):
        raise ValueError('Local settings are unavailable. Check LOCALAPPDATA.')
    ident = sha256(name.encode('utf-8')).hexdigest()[:24]
    return Path(user) / 'Den' / 'Camera' / (ident + '.json')


# DOC: camera_listener#profiles
class Profile:
    def __init__(self, name, data=None):
        self.sensor = Sensor()
        self.wall, self.desk = DEFAULTS['Laptop' if 'integrated' in name.lower() else 'Desktop']
        self.shape = None
        if data is not None:
            if (not isinstance(data, dict) or set(data) != {'version', 'wall', 'desk', 'sensor', 'shape'}
                    or data['version'] != 1 or not isinstance(data['sensor'], dict)):
                raise ValueError('Unknown profile.')
            self.wall, self.desk = rectangle(data['wall']), rectangle(data['desk'])
            shape = data['shape']
            if (not isinstance(shape, list) or len(shape) != 2
                    or any(type(v) is not int or not 1 <= v <= 8192 for v in shape)):
                raise ValueError('Bad frame size.')
            self.shape = tuple(shape)
            self.sensor = Sensor(data['sensor'])

    @classmethod
    def load(cls, name):
        try:
            path = profile_path(name)
            if path.stat().st_size > 65536:
                raise ValueError()
            data = json.loads(path.read_text(encoding='utf-8'))
            if not isinstance(data, dict):
                raise ValueError()
            return cls(name, data), ''
        except FileNotFoundError:
            return cls(name), ''
        except (OSError, TypeError, ValueError, OverflowError, RecursionError):
            return cls(name), 'Local setup unreadable. Check the boxes and redo calibration.'

    def size(self, shape):
        changed = self.shape is not None and self.shape != tuple(shape)
        if changed:
            self.sensor = Sensor()
        self.shape = tuple(shape)
        return changed

    def set_region(self, key, bounds):
        bounds = rectangle(bounds)
        if key not in ('wall', 'desk'):
            raise ValueError('Choose wall or desk.')
        if getattr(self, key) == bounds:
            return
        setattr(self, key, bounds)
        if key == 'wall':
            self.sensor.reset('light')
        self.sensor.reset('desk')
        self.sensor.reset('history')

    def save(self, name):
        if self.shape is None:
            raise ValueError('Wait for the preview.')
        path = profile_path(name)
        data = dict(version=1, wall=self.wall, desk=self.desk, shape=self.shape, sensor=self.sensor.export())
        raw = json.dumps(data, allow_nan=False).encode()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = None
        try:
            with NamedTemporaryFile(dir=path.parent, delete=False) as f:
                tmp = Path(f.name)
                f.write(raw)
            os.replace(tmp, path)
        finally:
            if tmp:
                tmp.unlink(missing_ok=True)


def is_fresh(stamp):
    return 0 <= time.monotonic() - stamp < MAX_AGE


# DOC: camera_listener#delivery
class Sender:
    def __init__(self, origin, fields):
        self.origin = den_agent.origin_value(origin)
        self.fields = tuple(fields)
        if not self.fields or set(self.fields) - den_agent.CAMERA_STATES.keys():
            raise ValueError('Choose light, desk or both.')
        self.enabled = threading.Event()
        self.enabled.set()
        self.last_at = -math.inf
        self.last_sample = -math.inf
        self.last = {}
        self.worker = None
        self.result = 'Waiting for a fresh reading…'

    def offer(self, stamp, reading):
        if (not self.enabled.is_set() or not is_fresh(stamp) or stamp <= self.last_sample
                or (self.worker and self.worker.is_alive())):
            return
        fields = {key: reading[key] for key in self.fields}
        now = time.monotonic()
        if now - self.last_at < (10 if fields == self.last else 5):
            return
        self.last_sample, self.last_at, self.last = stamp, now, fields
        self.worker = threading.Thread(target=self._send, args=(stamp, fields), daemon=True)
        self.worker.start()

    def _send(self, stamp, fields):
        def fresh():
            return self.enabled.is_set() and is_fresh(stamp)
        if not fresh():
            return
        if den_agent.report_camera(self.origin, fields, fresh):
            self.result = 'Accepted by Den at ' + time.strftime('%H:%M:%S')
        else:
            self.result = 'Delivery unconfirmed. Check Tailscale and Den permissions.'

    def close(self):
        self.enabled.clear()


# DOC: camera_listener#calibration
class Lesson:
    def __init__(self, kind):
        self.kind = kind
        self.begin = time.monotonic() + STEPS[kind]
        self.frames = []
        self.previous = -math.inf

    def add(self, stamp, gray, profile):
        if stamp < self.begin or stamp <= self.previous or not is_fresh(stamp):
            return False
        if stamp - self.previous > 1.6:
            self.frames.clear()
        self.previous = stamp
        self.frames.append(gray)
        if len(self.frames) < 8:
            return False
        profile.sensor.learn(self.kind, self.frames, profile.wall, profile.desk)
        profile.sensor.reset('history')
        return True

    def prompt(self):
        action = {'clear': 'Step away and leave the chair in place', 'occupied': 'Sit as usual',
                  'dark': 'Keep the room dark', 'bright': 'Keep the room bright'}[self.kind]
        left = math.ceil(self.begin - time.monotonic())
        if left > 0:
            return f'{action}. Starting in {left}…'
        return f'{action}. Sampling {len(self.frames)} of 8…'


def check(name, send=False):
    origin = private_origin() if send else None
    profile = Profile(name)
    source = camera_capture.Camera(camera_capture.find_ffmpeg(), name)
    last, count, reading = -math.inf, 0, None
    print('Starting a 12-second camera check. Only labels can leave this PC.', flush=True)
    try:
        source.start()
        end = time.monotonic() + 12
        while time.monotonic() < end:
            if source.error:
                raise ValueError(source.error)
            item = source.latest()
            if item and item[0] > last and is_fresh(item[0]):
                last, gray = item
                if profile.size(gray.shape):
                    count = 0
                reading = profile.sensor.update(gray, profile.wall, profile.desk)
                count += 1
            time.sleep(.08)
    finally:
        source.close()
    if not reading or count < 4 or not is_fresh(last):
        raise ValueError('No fresh reading. Check the camera selection and try again.')
    fields = {key: reading[key] for key in den_agent.CAMERA_STATES}
    print('Camera stopped.', ', '.join(fields.values()), flush=True)
    if origin:
        if not den_agent.report_camera(origin, fields, lambda: is_fresh(last)):
            raise ValueError('Delivery unconfirmed. Check Tailscale and Den permissions.')
        print('Accepted by Den.')
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description='Temporary camera check or local Den Camera window.',
                                     allow_abbrev=False)
    parser.add_argument('--check', metavar='CAMERA', help='Open this exact camera for up to 12 seconds.')
    parser.add_argument('--test-den', action='store_true', help='Send the check labels to your private Den.')
    args = parser.parse_args(argv)
    if args.test_den and not args.check:
        parser.error('--test-den requires --check CAMERA.')
    try:
        if args.check is not None:
            return check(args.check, args.test_den)
        if __package__:
            from .camera_window import run
        else:
            from camera_window import run
        run()
        return 0
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0


if __name__ == '__main__':
    sys.exit(main())
