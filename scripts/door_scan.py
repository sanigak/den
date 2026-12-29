"""Offline sound shortlist. DOC: door_scan#scan"""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
import shutil
import subprocess

import numpy as np

if __package__:
    from .door_index import coverage, index
else:
    from door_index import coverage, index


RATE = 8000
STEP = 160


def decode(chunk, executable=None):
    exe = executable or shutil.which('ffmpeg')
    if not exe:
        raise ValueError('FFmpeg is required for local decoding.')
    path = Path(chunk.path)
    if (not path.is_file() or path.is_symlink() or path.is_junction() or path.suffix != '.ogg'
            or not 0 < path.stat().st_size <= 16 * 1024 * 1024 or not 0 < chunk.seconds <= 600):
        raise ValueError('Expected a completed local recording.')
    command = [exe, '-nostdin', '-nostats', '-loglevel', 'error', '-xerror', '-protocol_whitelist', 'file',
               '-threads', '1', '-f', 'ogg', '-i', str(path.absolute()), '-map', '0:a:0', '-t',
               str(chunk.seconds + 2), '-ac', '1', '-ar', str(RATE), '-f', 's16le', 'pipe:1']
    result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=60,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    raw = result.stdout
    if result.returncode or not raw or len(raw) % 2 or abs(len(raw) / (2 * RATE) - chunk.seconds) > 1.01:
        raise ValueError('Bad audio or duration mismatch.')
    return np.frombuffer(raw, '<i2')


def impacts(samples):
    """Return local impact measurements without retaining waveforms."""
    n = len(samples) // STEP
    if n < 16:
        return [], -100., -100.
    values = samples[:n * STEP].reshape(n, STEP).astype(np.float32)
    values -= values.mean(axis=1, keepdims=True)
    db = 10 * np.log10((np.mean(values * values, axis=1) + 1) / (32768 ** 2))
    floor, loud = np.percentile(db, [50, 99])
    # Only compute spectra near local peaks exceeding an absolute noise gate.
    padded = np.pad(db, (50, 36), 'edge')
    near = np.lib.stride_tricks.sliding_window_view(padded[47:], 7)[:n]
    peaks = np.flatnonzero((db >= -48) & (db == near.max(axis=1)) & (db > padded[49:49+n]))
    if not len(peaks):
        return [], round(float(floor), 1), round(float(loud), 1)
    snippets = np.lib.stride_tricks.sliding_window_view(padded, 87)[peaks]
    rise = db[peaks] - np.median(snippets[:, 25:47], axis=1)
    attack = db[peaks] - snippets[:, 45:49].min(axis=1)
    decay = db[peaks] - np.median(snippets[:, 56:71], axis=1)
    eligible = (rise >= 9) & (attack >= 9) & (decay >= 3)
    peaks = peaks[eligible]
    if not len(peaks):
        return [], round(float(floor), 1), round(float(loud), 1)
    spectrum = np.abs(np.fft.rfft(values[peaks] * np.hanning(STEP), axis=1)) ** 2
    bands = np.add.reduceat(spectrum, [1, 3, 6, 10, 16, 24, 36, 52], axis=1)
    bands = np.sqrt(bands / np.maximum(bands.sum(axis=1, keepdims=True), 1))
    shape = snippets[eligible]
    envelope = np.column_stack([np.max(shape[:, lo:hi], axis=1) for lo, hi in (
        (0, 25), (25, 40), (40, 47), (47, 49), (49, 50), (51, 52), (52, 55), (55, 60), (60, 70), (70, 85))])
    envelope = np.clip((envelope - db[peaks, None]) / 40, -1, 1)
    signatures = np.hstack([bands, envelope])
    array = np.column_stack([(peaks + .5) / 50, db[peaks], rise[eligible], attack[eligible], decay[eligible],
                             signatures])
    return np.round(array, 4).tolist(), round(float(floor), 1), round(float(loud), 1)


def measure(chunk, start, end):
    try:
        samples = decode(chunk)
    except (OSError, subprocess.SubprocessError, ValueError):
        return dict(start=chunk.start.isoformat(), error='unreadable')
    t0 = max(start, chunk.start)
    lo = round((t0 - chunk.start).total_seconds() * RATE)
    hi = round((min(end, chunk.end) - chunk.start).total_seconds() * RATE)
    part = samples[lo:hi]
    rows, floor, loud = impacts(part)
    return dict(start=t0.isoformat(), seconds=len(part) / RATE, median=floor, p99=loud, peaks=rows)


def scan(root, start, end, workers=4):
    if (not 1 <= workers <= 8 or end - start > timedelta(days=8) or not Path(root).is_absolute()
            or str(root).startswith(('\\\\', '//'))):
        raise ValueError('Use a local absolute folder, up to eight days and 1–8 workers.')
    chunks = index(root, start, end)
    if coverage(chunks, start, end)['overlap_seconds']:
        raise ValueError('Resolve overlapping recordings before analysis.')
    if not shutil.which('ffmpeg'):
        raise ValueError('FFmpeg is required for local decoding.')
    with ThreadPoolExecutor(max_workers=workers) as pool:
        yield from pool.map(lambda c: measure(c, start, end), chunks)
