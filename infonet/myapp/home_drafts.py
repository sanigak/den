"""DOC: home_drafts#grammar"""
import re


_ERROR = 'Use a supported sentence with an available trigger and one exact scene name.'
_DAYS = {'weekdays': '01234', 'weekends': '56', 'daily': '0123456', 'every day': '0123456'}
_SCHEDULE = '|'.join(_DAYS)
_TIME = r'(?:[0-9]{1,2}(?::[0-5][0-9])? ?[ap]m|(?:[01][0-9]|2[0-3]):[0-5][0-9])'
_CLOCK = re.compile(rf'(?:(?P<days>{_SCHEDULE}) )?at (?P<start>{_TIME}|sunset)')
_ARRIVAL = re.compile(
    rf'when (?P<device>.+?) arrives(?: home)?(?: (?:on )?(?P<days>{_SCHEDULE}))? '
    rf'between (?P<start>{_TIME}) and (?P<end>{_TIME})'
)


def _normalize(value):
    return ' '.join(value.casefold().split())


def _choice(choices, label, prefix=''):
    keys = [key for key, title in choices.items() if key.startswith(prefix) and _normalize(title) == label]
    if len(keys) != 1:
        raise ValueError(_ERROR)
    return keys[0]


def _time(value):
    if not value.endswith('m'):
        return value
    number, _, minute = value[:-2].strip().partition(':')
    hour = int(number)
    if not 1 <= hour <= 12:
        raise ValueError(_ERROR)
    hour = hour % 12 + (12 if value.endswith('pm') else 0)
    return f'{hour:02d}:{minute or "00"}'


def parse_draft(text, triggers, scenes):
    if not isinstance(text, str) or len(text) > 200 or not text.isprintable():
        raise ValueError(_ERROR)
    sentence = _normalize(text)
    clause, separator, label = sentence.partition(', run ')
    if not separator or sentence.count(',') != 1:
        raise ValueError(_ERROR)
    scene = _choice(scenes, label)
    clock = _CLOCK.fullmatch(clause)
    arrival = _ARRIVAL.fullmatch(clause)
    if arrival:
        trigger = _choice(triggers, arrival['device'] + ' arrives home', 'phone:')
        start, end = _time(arrival['start']), _time(arrival['end'])
        if start >= end:
            raise ValueError(_ERROR)
    elif clock and clock['start'] == 'sunset':
        trigger = _choice(triggers, 'sunset', 'sensor:')
        start, end = '00:00', '23:59'
    elif clock and 'clock' in triggers:
        trigger, start, end = 'clock', _time(clock['start']), ''
    else:
        raise ValueError(_ERROR)
    days = (clock or arrival)['days'] or 'daily'
    return dict(name=scenes[scene], trigger=trigger, days=list(_DAYS[days]), start=start,
                end=end, scene=scene, mode='observe', door='')
