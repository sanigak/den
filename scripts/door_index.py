"""DOC: door_index#index"""
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
import re
import stat


_DATE = r'[0-9]{4}-[0-9]{2}-[0-9]{2}'
_TIME = r'[0-9]{2}-[0-9]{2}-[0-9]{2}'
_LIMIT = timedelta(minutes=10)
_FINAL = re.compile(
    rf'({_DATE})_({_TIME})_to_(?:({_DATE})_)?({_TIME})(?:_(?:[2-9]|[1-9][0-9]+))?\.ogg'
)


def _interval(start, end):
    if (not isinstance(start, datetime) or not isinstance(end, datetime)
            or start.tzinfo is not None or end.tzinfo is not None or start >= end):
        raise ValueError('Use increasing local timestamps without a time zone.')


@dataclass(frozen=True)
class Chunk:
    path: Path = field(repr=False)
    start: datetime
    end: datetime

    def __post_init__(self):
        _interval(self.start, self.end)

    @property
    def seconds(self):
        return (self.end - self.start).total_seconds()


def _chunk(path, day):
    match = _FINAL.fullmatch(path.name)
    if not match or match[1] != day or match[3] == day:
        return None
    try:
        start = datetime.fromisoformat(day + 'T' + match[2].replace('-', ':'))
        end = datetime.fromisoformat((match[3] or day) + 'T' + match[4].replace('-', ':'))
    except ValueError:
        return None
    if not timedelta(0) < end - start <= _LIMIT:
        return None
    return Chunk(path, start, end)


def _regular(path, check):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    # Cloud placeholders may be ordinary files with a reparse tag.
    return check(info.st_mode) and not path.is_junction()


def index(root: Path, start: datetime, end: datetime) -> list[Chunk]:
    _interval(start, end)
    chunks = []
    root = Path(root)
    try:
        if not _regular(root, stat.S_ISDIR):
            raise ValueError('Choose a regular recorder archive directory.')
        first = start.date().toordinal()
        if first > 1 and (start - _LIMIT).date() < start.date():
            first -= 1
        last = (end - timedelta(microseconds=1)).date().toordinal()
        for ordinal in range(first, last + 1):
            day = date.fromordinal(ordinal).isoformat()
            folder = root / day
            if not _regular(folder, stat.S_ISDIR):
                continue
            for path in folder.iterdir():
                chunk = _chunk(path, day)
                if (chunk and chunk.start < end and chunk.end > start
                        and _regular(path, stat.S_ISREG)):
                    chunks.append(chunk)
    except OSError:
        raise ValueError('Could not inspect the recorder archive.') from None
    return sorted(chunks, key=lambda item: (item.start, item.end, item.path.name))


# DOC: door_index#coverage
def coverage(chunks, start: datetime, end: datetime) -> dict:
    _interval(start, end)
    spans = sorted((max(item.start, start), min(item.end, end)) for item in chunks
                   if item.start < end and item.end > start)
    cursor = start
    gaps = []
    overlap = missing = timedelta(0)
    for left, right in spans:
        if cursor < left:
            gaps.append([cursor.isoformat(), left.isoformat()])
            missing += left - cursor
        elif left < cursor:
            overlap += min(cursor, right) - left
        cursor = max(cursor, right)
    if cursor < end:
        gaps.append([cursor.isoformat(), end.isoformat()])
        missing += end - cursor
    return {
        'files': len(spans), 'seconds': (end - start - missing).total_seconds(),
        'overlap_seconds': overlap.total_seconds(), 'gap_seconds': missing.total_seconds(),
        'gaps': gaps,
    }
