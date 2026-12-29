"""DOC: room_activity#levels"""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
import shutil
import subprocess

import numpy as np

if __package__:
    from .door_scan import RATE, decode
    from .door_index import coverage, index
else:
    from door_scan import RATE, decode
    from door_index import coverage, index


def levels(samples):
    """One row per complete second. Columns describe quiet, typical, loud, peak and changing sound."""
    if samples.ndim != 1 or samples.dtype != np.int16:
        raise ValueError('Expected mono 8 kHz signed 16-bit samples.')
    n = len(samples) // RATE
    if not n:
        return np.empty((0, 5))
    frames = samples[:n * RATE].reshape(n, 50, RATE // 50).astype(np.float32)
    frames -= frames.mean(axis=2, keepdims=True)
    power = np.mean(frames ** 2, axis=2)
    db = 10 * np.log10((power + 1) / (32768 ** 2))
    ordered = np.sort(db, axis=1)
    return np.column_stack((ordered[:, [4, 24, 44, 49]], np.mean(np.abs(np.diff(db, axis=1)), axis=1)))


def classify(rows):
    """Return one trailing activity decision per second, with NaN for incomplete windows."""
    if rows.ndim != 2 or rows.shape[1] != 5:
        raise ValueError('Expected rows from levels().')
    result = np.full(len(rows), np.nan)
    if len(rows) >= 15:
        windows = np.lib.stride_tricks.sliding_window_view(rows[:, 2], 15)
        valid = np.isfinite(windows).all(axis=1)
        result[14:] = np.where(valid, (windows >= -34).sum(axis=1) >= 6, np.nan)
    return result


def minutes(states):
    if states.ndim != 1 or len(states) % 60:
        raise ValueError('Use full minutes.')
    return [int(row.sum()) if np.isfinite(row).all() else None for row in states.reshape(-1, 60)]


def _part(chunk, start, end):
    try:
        pcm = decode(chunk)
    except (OSError, subprocess.SubprocessError, ValueError):
        return chunk.start, None
    t0 = max(chunk.start, start)
    low = int((t0 - chunk.start).total_seconds()) * RATE
    high = int((min(end, chunk.end) - chunk.start).total_seconds()) * RATE
    return t0, levels(pcm[low:high])


def timeline(root, start, end, workers=4):
    if (not 1 <= workers <= 8 or end - start > timedelta(days=8) or start.microsecond or end.microsecond
            or not Path(root).is_absolute() or str(root).startswith(('\\\\', '//'))):
        raise ValueError('Choose a local archive and at most eight days with whole seconds.')
    if not shutil.which('ffmpeg'):
        raise ValueError('FFmpeg is required.')
    chunks = index(root, start, end)
    if coverage(chunks, start, end)['overlap_seconds']:
        raise ValueError('Ambiguous recording times.')
    output = np.full((int((end - start).total_seconds()), 5), np.nan, dtype=np.float32)
    failed = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for t0, part in pool.map(lambda chunk: _part(chunk, start, end), chunks):
            if part is None:
                failed += 1
            else:
                i = int((t0 - start).total_seconds())
                output[i:i+len(part)] = part
    return output, failed
