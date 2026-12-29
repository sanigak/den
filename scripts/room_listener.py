"""DOC: room_activity#listener"""
import argparse
from datetime import datetime, timedelta
from pathlib import Path
import re
import subprocess
import time

import numpy as np

if __package__:
    from . import den_agent
    from .room_activity import RATE, classify, levels
    from .door_index import index
else:
    import den_agent
    from room_activity import RATE, classify, levels
    from door_index import index


ACTIVE = re.compile(r'(\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d)_in-progress(?:_\d+)?\.ogg')
LIMIT = 3 * 1024 * 1024
MAX_SKEW = 8


def growing(root, now):
    found = []
    for day in {now.date(), (now - timedelta(minutes=6)).date()}:
        folder = root / day.isoformat()
        if not folder.is_dir() or folder.is_symlink() or folder.is_junction():
            continue
        for path in folder.glob('*_in-progress*.ogg'):
            match = ACTIVE.fullmatch(path.name)
            if not match or not path.is_file() or path.is_symlink() or path.is_junction():
                continue
            stamp = datetime.strptime(match[1], '%Y-%m-%d_%H-%M-%S')
            if stamp.date() == day and -MAX_SKEW <= (now - stamp).total_seconds() <= 315:
                found.append((stamp, path))
    return max(found) if len(found) == 1 else None


def audio(path, exe):
    with path.open('rb') as source:
        raw = source.read(LIMIT + 1)
    if not raw.startswith(b'OggS') or len(raw) > LIMIT:
        raise ValueError('Invalid source.')
    command = [str(exe), '-nostdin', '-loglevel', 'error', '-threads', '1', '-protocol_whitelist', 'pipe',
               '-f', 'ogg', '-i', 'pipe:0', '-map', '0:a:0', '-t', '307', '-ar', str(RATE),
               '-ac', '1', '-f', 's16le', 'pipe:1']
    result = subprocess.run(command, input=raw, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            timeout=4, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if result.returncode or not result.stdout:
        raise ValueError('Waiting for a completed audio page.')
    return np.frombuffer(result.stdout, '<i2')


def recent(root, exe, now):
    current = growing(root, now)
    if not current:
        return None
    start, path = current
    samples = audio(path, exe)
    complete = len(samples) // RATE
    end = start + timedelta(seconds=complete)
    if not complete or abs((now - end).total_seconds()) > MAX_SKEW or complete > 305:
        return None
    tail = samples[max(0, complete - 15) * RATE:complete * RATE]
    needed = 15 * RATE - len(tail)
    if needed:
        previous = index(root, start - timedelta(seconds=15), start)
        if len(previous) != 1 or previous[0].end != start:
            return None
        prior = audio(previous[0].path, exe)
        if len(prior) < needed or abs(len(prior) / RATE - previous[0].seconds) > .55:
            return None
        tail = np.concatenate([prior[-needed:], tail])
    decision = classify(levels(tail))[-1]
    if not np.isfinite(decision):
        return None
    return end, 'active' if decision else 'quiet'


def watch(root, exe, seconds, origin=None):
    until = time.monotonic() + seconds
    last_end = last_sent = None
    last_state = None
    while time.monotonic() < until:
        try:
            result = recent(root, exe, datetime.now())
        except (OSError, ValueError, subprocess.SubprocessError):
            result = None
        if (result and abs((datetime.now() - result[0]).total_seconds()) <= MAX_SKEW
                and (last_end is None or result[0] > last_end)):
            last_end, state = result
            if last_sent is None or state != last_state or time.monotonic() - last_sent >= 10:
                last_sent, last_state = time.monotonic(), state
                if not origin:
                    message = 'local only'
                elif den_agent.report_room_activity(origin, state):
                    message = 'accepted'
                else:
                    message = 'delivery unconfirmed'
                print(last_end.strftime('%H:%M:%S'), state, message, flush=True)
        else:
            print('Waiting for fresh recorder data.', flush=True)
        time.sleep(max(0, min(3, until - time.monotonic())))


def main(argv=None):
    parser = argparse.ArgumentParser(description='Temporary room sound check using the existing local recorder.',
                                     allow_abbrev=False)
    project = Path(__file__).resolve().parents[1]
    parser.add_argument('--recorder', type=Path, default=project.parent / 'audio_recorder')
    output = parser.add_mutually_exclusive_group()
    output.add_argument('--origin', type=den_agent.origin_value, help='Send only active or quiet to this Den host.')
    output.add_argument('--test-den', action='store_true', help='Use the private Den address for a two-minute check.')
    parser.add_argument('--seconds', type=int, default=120)
    args = parser.parse_args(argv)
    args.recorder = args.recorder.absolute()
    if args.test_den:
        try:
            url = (project / 'deploy' / 'live-url.txt').read_text(encoding='utf-8-sig').strip().rstrip('/')
            args.origin = den_agent.origin_value(url)
            if not url.startswith('https://') or not url.endswith('.ts.net'):
                raise ValueError()
        except (ValueError, OSError, argparse.ArgumentTypeError):
            parser.error('Could not read the private Den HTTPS address.')
        args.seconds = 120
    if (not args.recorder.is_absolute() or str(args.recorder).startswith(('\\\\', '//'))
            or not 10 <= args.seconds <= 3600):
        parser.error('Use a local recorder directory and 10 to 3600 seconds.')
    root = args.recorder / 'recordings'
    exe = args.recorder / 'bin' / 'ffmpeg.exe'
    if (not root.is_dir() or not exe.is_file() or root.resolve() != root or exe.resolve() != exe
            or not (args.recorder / 'recorder.py').is_file()):
        parser.error('Use the existing recorder project with its own FFmpeg executable.')
    try:
        watch(root, exe, args.seconds, args.origin)
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
