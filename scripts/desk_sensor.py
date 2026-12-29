"""DOC: desk_sensor#measurement"""
from collections import deque
from copy import deepcopy
from math import isfinite, sqrt
from numbers import Real

import numpy as np


_LIGHT = {'dark', 'bright'}
_DESK = {'clear', 'occupied'}
_SCALES = dict(tone=12, contrast=9, center=12, middle_contrast=11,
               horizontal=14, vertical=16, across=3.5, down=3.5,
               asymmetry=9, border_contrast=8, center_edges=4)


def _crop(gray, bounds, name, minimum):
    if (not isinstance(bounds, (list, tuple)) or len(bounds) != 4
            or any(isinstance(x, bool) or not isinstance(x, Real) or not 0 <= x <= 1 for x in bounds)):
        raise ValueError(f'Choose a {name} region inside the preview.')
    h, w = gray.shape
    x0, y0, x1, y1 = [round(float(x) * size) for x, size in zip(bounds, (w, h, w, h))]
    if x1 - x0 < minimum or y1 - y0 < minimum:
        raise ValueError(f'Choose a larger {name} region.')
    return gray[y0:y1, x0:x1]


def _pool(region):
    h, w = region.shape
    dy, dx = max(1, h // 32), max(1, w // 48)
    rows, cols = h // dy, w // dx
    tiles = region[:rows * dy, :cols * dx].reshape(rows, dy, cols, dx)
    return tiles.mean(axis=(1, 3), dtype=np.float32)


def _observe(gray, wall, desk):
    if not isinstance(gray, np.ndarray) or gray.dtype != np.uint8 or gray.ndim != 2:
        raise ValueError('Use a grayscale camera frame.')
    patch = _pool(_crop(gray, wall, 'wall', 6))
    area = _pool(_crop(gray, desk, 'desk', 16))
    low, middle, high = np.percentile(patch, (20, 50, 80))
    value = float(middle)
    good = 3 <= value <= 252 and high - low <= 60 and _pool(gray).std() >= 3
    return value, good, patch, area


def _signature(value, area):
    normalized = (area - value) * min(1.6, max(.65, 128 / value))
    h, w = normalized.shape
    middle = normalized[h // 5:h - h // 5, w // 4:w - w // 4]
    edges = np.concatenate((normalized[:, :w // 8], normalized[:, w - w // 8:]), axis=1)
    band = normalized[h // 3:h * 2 // 3, w // 4:w * 3 // 4]
    mean = normalized.mean()
    return dict(wall=value, tone=float(mean), contrast=float(normalized.std()),
                center=float(middle.mean() - mean), middle_contrast=float(middle.std()),
                horizontal=float(normalized[:, :w // 2].mean() - normalized[:, w // 2:].mean()),
                vertical=float(normalized[:h // 2].mean() - normalized[h // 2:].mean()),
                asymmetry=float(np.abs(normalized - normalized[:, ::-1]).mean()),
                border_contrast=float(edges.std()),
                center_edges=float(np.abs(np.diff(band, axis=0)).mean()),
                across=float(np.abs(np.diff(normalized, axis=1)).mean()),
                down=float(np.abs(np.diff(normalized, axis=0)).mean()))


def _distance(a, b):
    gaps = [abs(a[k] - b[k]) / s for k, s in _SCALES.items()]
    return max(sqrt(sum(x * x for x in gaps) / len(gaps)), .44 * max(gaps))


def _similar_light(a, b):
    return abs(a - b) <= max(12, .18 * min(a, b))


def _number(value, low, high):
    return type(value) in (float, int) and low <= value <= high and isfinite(value)


# DOC: desk_sensor#calibration
def _validate(data):
    bad = 'Reset the camera calibration and teach the views again.'
    if (not isinstance(data, dict) or type(data.get('version')) is not int or data['version'] != 1
            or set(data) - _LIGHT - _DESK - {'version'}):
        raise ValueError(bad)
    for kind in _LIGHT.intersection(data):
        if not _number(data[kind], 3, 252):
            raise ValueError(bad)
    if _LIGHT <= data.keys() and data['bright'] - data['dark'] < 22:
        raise ValueError('Choose a wall where lights on and off look more different.')
    for kind in _DESK.intersection(data):
        ref = data[kind]
        if not isinstance(ref, dict) or set(ref) != set(_SCALES) | {'wall'}:
            raise ValueError(bad)
        if not _number(ref['wall'], 32, 240):
            raise ValueError(bad)
        for key in _SCALES:
            minimum = -408 if key in ('tone', 'center', 'horizontal', 'vertical') else 0
            if not _number(ref[key], minimum, 408):
                raise ValueError(bad)
        if ref['contrast'] < 6:
            raise ValueError('Include more of the chair and its surroundings.')
    if _DESK <= data.keys():
        a, b = data['clear'], data['occupied']
        if not _similar_light(a['wall'], b['wall']):
            raise ValueError('Teach both desk views in the same lighting.')
        if _distance(a, b) < .85:
            raise ValueError('The desk views look too similar. Frame the chair more tightly.')


def _moving(first, current):
    delta = first - current
    return float(np.mean(delta * delta)) > 9 ** 2 or float(np.mean(np.abs(delta) > 22)) > .035


class Sensor:
    def __init__(self, data=None):
        profile = {'version': 1} if data is None else data
        _validate(profile)
        self._profile = deepcopy(profile)
        self._levels = deque(maxlen=3)
        self._matches = deque(maxlen=3)

    def learned(self):
        return set(self._profile) - {'version'}

    def export(self):
        return deepcopy(self._profile)

    def reset(self, kind):
        if kind not in ('light', 'desk', 'history'):
            raise ValueError('Reset light, desk or history.')
        if kind != 'history':
            for ref in _LIGHT if kind == 'light' else _DESK:
                self._profile.pop(ref, None)
        self._levels.clear()
        self._matches.clear()

    def _level(self, value):
        if _LIGHT <= self._profile.keys():
            dark = self._profile['dark']
            value = 255 * (value - dark) / (self._profile['bright'] - dark)
        return min(100, max(0, round(value * 100 / 255)))

    def _visible(self, value, area):
        return (32 <= value <= 240 and self._level(value) >= 26
                and 22 <= area.mean() <= 235 and area.std() >= 6)

    def learn(self, kind, frames, wall, desk):
        if not isinstance(kind, str) or kind not in _LIGHT | _DESK:
            raise ValueError('Choose dark, bright, clear or occupied.')
        if not isinstance(frames, list) or len(frames) < 6:
            raise ValueError('Wait for at least six stable camera frames.')
        references = []
        for i, gray in enumerate(frames):
            value, good, patch, area = _observe(gray, wall, desk)
            if not good:
                raise ValueError('Check the lens and choose an evenly lit wall.')
            if i == 0:
                first, first_area = patch, area
            if gray.shape != frames[0].shape:
                raise ValueError('Keep the camera resolution fixed.')
            if _moving(first, patch) or _moving(first_area, area):
                raise ValueError('Hold still and let the lighting settle before trying again.')
            if kind in _DESK:
                if not self._visible(value, area):
                    raise ValueError('Light the desk and include the chair in the frame.')
                references.append(_signature(value, area))
            else:
                references.append(value)
        if kind in _LIGHT:
            candidate = round(float(np.median(references)), 2)
        else:
            candidate = {k: round(float(np.median([r[k] for r in references])), 2) for k in references[0]}
        profile = {**self._profile, kind: candidate}
        _validate(profile)
        self._profile = profile
        self.reset('history')

    def _match(self, value, area):
        a, b = self._profile['clear'], self._profile['occupied']
        if (not self._visible(value, area) or not _similar_light(value, a['wall'])
                or not _similar_light(value, b['wall'])):
            return 'unclear'
        sample = _signature(value, area)
        clear, occupied = _distance(sample, a), _distance(sample, b)
        near, far = sorted((clear, occupied))
        if near > min(1.1, .44 * _distance(a, b), .63 * far):
            return 'unclear'
        return 'clear' if clear < occupied else 'occupied'

    # DOC: desk_sensor#readings
    def update(self, gray, wall, desk):
        try:
            value, good, _, area = _observe(gray, wall, desk)
        except ValueError:
            self.reset('history')
            raise
        level = self._level(value)
        light = 'unclear'
        occupancy = 'calibrate' if not _DESK <= self._profile.keys() else 'unclear'
        if not good:
            self.reset('history')
        else:
            self._levels.append(level)
            level = int(np.median(self._levels))
            light = 'dark' if level < 26 else 'dim' if level < 58 else 'bright'
            if occupancy != 'calibrate':
                match = self._match(value, area)
                self._matches.append(match)
                if len(self._matches) == 3 and len(set(self._matches)) == 1:
                    occupancy = match
        return dict(ambient_light=light, desk_occupancy=occupancy, level=level)
