"""DOC: den_tv_export#running"""
import argparse
import base64
from contextlib import closing
from datetime import date, datetime, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit


STATION = Path(__file__).resolve().parents[2] / 'den-tv'
MAX_BYTES = 8 * 1024 * 1024
LIMITS = {'stories': 500, 'prep': 500, 'history': 5000}
CARD_KEYS = {'kind', 'id', 'desk', 'label', 'title', 'detail', 'notice', 'source',
             'area', 'starts_at', 'checked_at', 'expires_at'}
PNG = re.compile(r'data:image/png;base64,iVBORw0KGgo[A-Za-z0-9+/]{10,24000}={0,2}')


def _require(valid):
    if not valid:
        raise ValueError('Invalid Den TV data or destination.')


def _modules():
    for filename in ('bulletins.py', 'editor_log.py', 'program.py'):
        _require((STATION / filename).is_file())
    sys.path.insert(0, str(STATION))
    try:
        import bulletins
        import program
    finally:
        sys.path.pop(0)
    for module in (bulletins, program):
        _require(Path(module.__file__).resolve().parent == STATION)
    return bulletins, program


def _optional(path):
    try:
        path.stat()
    except FileNotFoundError:
        return False
    _require(path.is_file() and not path.is_symlink())
    return True


# DOC: den_tv_export#stories
def _stories(source, desk, now):
    path = source / 'bulletins.local.sqlite3'
    exists = _optional(path)
    catalog = desk.catalog(path)
    if exists and not catalog:
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
            db.execute('SELECT id, story FROM bulletins LIMIT 0')
    rows = []
    for original in catalog:
        _require(type(original) is dict)
        if datetime.fromisoformat(desk.instant(original.get('expires_at'))) <= now:
            continue
        row = desk.checked(original)
        _require(datetime.fromisoformat(row['checked_at']) <= now)
        rows.append(row)
        _require(len(rows) <= LIMITS['stories'])
    # Catalog order breaks ties after the station's stable sorts.
    rows.sort(key=lambda r: r['checked_at'], reverse=True)
    rows.sort(key=lambda r: desk.AREAS.index(r['area']) if r['area'] in desk.AREAS else len(desk.AREAS))
    local, other = [], []
    for row in rows:
        at = max(now, datetime.fromisoformat(row['starts_at']))
        front, back = desk.live_cards([row], at)
        _require(len(front) + len(back) == 1)
        card = (front or back)[0].copy()
        card.update(starts_at=row['starts_at'], checked_at=row['checked_at'])
        if 'photo' in row:
            card.pop('photo', None)
        (local if front else other).append(card)
    return local + other


def _https(url):
    _require(type(url) is str and url.isprintable() and not re.search(r'[\s\\]', url))
    parsed = urlsplit(url)
    _require(parsed.scheme == 'https' and parsed.hostname and parsed.username is None
             and parsed.password is None)


def _validate_card(card, desk):
    _require(type(card) is dict and CARD_KEYS <= card.keys() <= CARD_KEYS | {'link', 'qr', 'photo'})
    _require(all(type(card[key]) is str and card[key].isprintable() for key in CARD_KEYS))
    _require(card['kind'] == 'bulletin' and card['label'] == desk.DESKS[card['desk']])
    _require(len(card['label']) <= 40)
    for key in ('starts_at', 'checked_at', 'expires_at'):
        _require(2 <= datetime.fromisoformat(card[key]).year <= 9998)
    row = desk.checked(dict(card, url=card.get('link', ''), photo=None))
    _require(all(row[key] == card[key] for key in row if key != 'url'))
    _require(('qr' in card) == ('link' in card))
    if 'link' in card:
        _https(card['link'])
        qr = card['qr']
        _require(type(qr) is str and PNG.fullmatch(qr))
        _require(base64.b64decode(qr.partition(',')[2], validate=True).startswith(b'\x89PNG\r\n\x1a\n'))
    if 'photo' in card:
        photo = card['photo']
        _require(type(photo) is dict and set(photo) == {'url', 'alt', 'credit', 'page'})
        _require(all(type(value) is str and value.isprintable() and value.strip() for value in photo.values()))
        _require(len(photo['alt']) <= 180 and len(photo['credit']) <= 140 and len(photo['page']) <= 900)
        _require(re.fullmatch(r'/assets/venues/(forest|market|momi|panorama|stadium)\.jpg', photo['url']))
        _require(any(venue['path'] == photo['url'] for venue in desk.VENUES.values()))
        _require((STATION / photo['url'][1:]).is_file())
        _https(photo['page'])


# DOC: den_tv_export#observations
def _history(source):
    path = source / 'project-history.local.sqlite3'
    if not _optional(path):
        return []
    result = {}
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
        rows = db.execute('SELECT id, last_active, first_done FROM observations '
                          'WHERE last_active IS NOT NULL AND first_done IS NOT NULL ORDER BY id')
        for key, lower, upper in rows:
            match = re.fullmatch(r'/projects/([0-9]+)/(?:edit/)?', key) if type(key) is str else None
            if not match:
                continue
            number = match[1].lstrip('0') or '0'
            item = {'id': number, 'lower': lower, 'upper': upper}
            _require(number not in result or result[number] == item)
            result[number] = item
            _require(len(result) <= LIMITS['history'])
    return list(result.values())


def _validate(data, desk):
    _require(type(data) is dict and set(data) == {'version', *LIMITS})
    _require(type(data['version']) is int and data['version'] == 1)
    for field, limit in LIMITS.items():
        _require(type(data[field]) is list and len(data[field]) <= limit)
    for card in data['stories']:
        _validate_card(card, desk)
    for rule in data['prep']:
        _require(type(rule) is dict and set(rule) == {'recipe_id', 'days_before', 'message'})
        _require(type(rule['recipe_id']) is str and re.fullmatch('[0-9]{1,19}', rule['recipe_id']))
        _require(type(rule['days_before']) is int and 0 <= rule['days_before'] <= 6)
        _require(type(rule['message']) is str and rule['message'].isprintable()
                 and rule['message'].strip() and len(rule['message']) <= 140)
    for item in data['history']:
        _require(type(item) is dict and set(item) == {'id', 'lower', 'upper'})
        _require(type(item['id']) is str and re.fullmatch('[0-9]{1,19}', item['id']))
        for field in ('lower', 'upper'):
            value = item[field]
            _require(type(value) is str and date.fromisoformat(value).isoformat() == value)
        _require(item['lower'] <= item['upper'])
    for items in (data['history'], data['stories']):
        _require(len({item['id'] for item in items}) == len(items))


def _snapshot(source, now, desk, program):
    _require(source.is_absolute() and source.is_dir() and now.utcoffset() is not None)
    path = source / 'prep.local.json'
    rules = program.read_rules(path) if _optional(path) else []
    _require(len(rules) <= LIMITS['prep'])
    prep = [dict(recipe_id=str(rule['recipe_id']), days_before=rule['days_before'],
                 message=rule['message'].strip()) for rule in rules]
    data = {'version': 1, 'stories': _stories(source, desk, now), 'prep': prep, 'history': _history(source)}
    _validate(data, desk)
    return data


# DOC: den_tv_export#publication
def _unique(pairs):
    result = dict(pairs)
    _require(len(pairs) == len(result))
    return result


def _publish(destination, data, desk):
    _require(destination.is_absolute() and destination.suffix.lower() == '.json')
    _require(not str(destination).startswith(('\\\\', '//')) and ':' not in destination.name)
    _require(destination.parent.is_dir() and not destination.is_symlink())
    if _optional(destination):
        with destination.open('rb') as old:
            previous = old.read(MAX_BYTES + 1)
        _require(len(previous) <= MAX_BYTES)
        _validate(json.loads(previous.decode('utf-8'), object_pairs_hook=_unique), desk)
    payload = json.dumps(data, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')
    _require(len(payload) <= MAX_BYTES)
    stage = None
    try:
        with NamedTemporaryFile(dir=destination.parent, prefix='.den-tv-', delete=False) as stream:
            stage = Path(stream.name)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(stage, destination)
    finally:
        if stage is not None:
            stage.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Export Den TV sources to a private snapshot.', allow_abbrev=False)
    parser.add_argument('--destination', required=True, type=Path, help='Absolute private JSON file path.')
    args = parser.parse_args(argv)
    try:
        desk, program = _modules()
        data = _snapshot(STATION, datetime.now(timezone.utc), desk, program)
        _publish(args.destination, data, desk)
    except Exception:
        # Third-party encoding errors may contain private text.
        if sys.stderr:
            print('Den TV export failed. Check the source files, dependencies and destination.', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
