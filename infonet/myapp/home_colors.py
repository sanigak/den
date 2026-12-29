"""DOC: home_lighting#patterns"""
from hashlib import sha256
import re

from .security import InputError


# Names, device values and preview colors.
PALETTE = [
    ('Red', '#ff1729'), ('Coral', '#ff7056'), ('Amber', '#ff9e19'), ('Gold', '#ffda37'),
    ('Lime', '#adf645'), ('Mint', '#3ee4a7'), ('Teal', '#00c7bc'), ('Ice', '#4ccaff'),
    ('Blue', '#2546ff'), ('Violet', '#823bff'), ('Orchid', '#d15aff'), ('Pink', '#ff368a'),
]
WHITES = [
    ('Candle', 2000, '#ffad58'), ('Warm', 2700, '#ffcf8a'), ('Soft', 3200, '#ffdeb4'),
    ('Clear', 4000, '#fff0d7'), ('Daylight', 5000, '#fffaf6'), ('Cool', 6500, '#e3f2ff'),
]
COLORS = {value: name for name, value in PALETTE}
COLORS.update({str(k): f'{name} · {k} K' for name, k, _ in WHITES})
EFFECTS = {
    'breathe': ('Breathe', 'Fade smoothly down and back up.'),
    'flag': ('Red, white & blue', 'Three colors in order, together across the room.'),
    'aurora': ('Aurora', 'Mint, deep blue and violet drift from lamp to lamp.'),
    'volley': ('Neon volley', 'Pink and blue trade places across the room.'),
    'embers': ('Embers', 'A slow, uneven glow of amber and candlelight.'),
    'chase': ('Spotlight', 'Pass one pool of light from lamp to lamp.'),
    'flash': ('Flash twice', 'Two spaced pulses between low and medium brightness.'),
    'custom': ('Your sequence', 'Tap up to six colors in the order you want.'),
}


def group_key(keys):
    return sha256(','.join(sorted(keys)).encode()).hexdigest()[:20]


def color_value(text):
    if not isinstance(text, str):
        raise InputError('Choose a color.')
    if re.fullmatch('#[0-9A-Fa-f]{6}', text) and text != '#000000':
        return text.lower()
    if re.fullmatch('[0-9]{4}', text) and 2000 <= int(text) <= 6500:
        return int(text)
    raise InputError('Choose a color or a white between 2000 and 6500 K.')


def scene_command(saved):
    levels, colors = {}, {}
    for key, item in saved.items():
        if isinstance(item, dict):
            colors[key] = item['color']
            item = item['level']
        levels[key] = item
    return {'levels': levels, **({'colors': colors} if colors else {})}


def pattern(spec, count):
    kind, speed, peak = spec['kind'], spec['speed'], spec['level']
    if (kind not in EFFECTS or speed not in (1500, 2500, 4000) or not 1 <= count <= 8
            or type(peak) is not int or not 1 <= peak <= 100):
        raise InputError('Choose an effect and up to eight lights.')
    tone = color_value(spec['color'])
    red, _, amber, _, _, mint, teal, ice, blue, violet, _, pink = (c for _, c in PALETTE)
    values = [tone]
    levels = [100]
    shift = 0
    fade = speed - 200
    length = 6
    if kind == 'flag':
        values, fade = [red, 5000, blue], 350
    elif kind == 'aurora':
        values, shift = [mint, teal, ice, blue, violet, blue], 1
    elif kind == 'volley':
        values, shift, fade = [pink, blue], 1, 650
    elif kind == 'embers':
        values, levels, shift = [2000, amber, 2000, amber], [40, 80, 55, 100], 1
        length = 8
    elif kind == 'breathe':
        levels = [10, 100]
    elif kind == 'chase':
        width = max(2, count)
        levels, shift = [100] + [12] * (width - 1), -1
        length = width * 2 if width * 2 * speed <= 36000 else width
    elif kind == 'flash':
        speed, fade, length = 1500, 150, 4
        peak, levels = min(65, max(2, peak)), [100, 30]
    elif kind == 'custom':
        if not 2 <= len(spec['sequence']) <= 6 or spec['blend'] not in ('steps', 'fade', 'wave'):
            raise InputError('Pick two to six colors and a transition.')
        values = [color_value(c) for c in spec['sequence']]
        shift = int(spec['blend'] == 'wave')
        if spec['blend'] == 'steps':
            fade = 350
        length = len(values) * (2 if len(values) * speed * 2 <= 36000 else 1)
    frames = []
    for i in range(length):
        looks = []
        for j in range(count):
            step = i + j * shift
            level = max(1, round(peak * levels[step % len(levels)] / 100))
            looks.append((values[step % len(values)], level))
        frames.append((speed, fade, looks))
    return frames
