"""DOC: workouts#records"""
from collections import deque
from dataclasses import dataclass, field
from math import ceil, floor


MAX_ESTIMATE_REPS = 15


def rep_factor(reps):
    return 30 if reps == 1 else 30 + reps


def estimated_max(lb, reps):
    if lb <= 0 or not 1 <= reps <= MAX_ESTIMATE_REPS:
        return None
    return lb * rep_factor(reps) / 30


@dataclass
class LiftRecords:
    best: dict | None = None
    by_weight: dict = field(default_factory=dict)
    recent: deque = field(default_factory=lambda: deque(maxlen=8))

    def winning_loads(self):
        if self.best is None:
            return []
        # Integer half-pounds keep exact ties out of the winning range.
        score = int(self.best['lb'] * 2) * rep_factor(self.best['reps'])
        return [(score // rep_factor(n) + 1) / 2 for n in range(1, MAX_ESTIMATE_REPS + 1)]

    def count_set(self, entry, day):
        lb, reps = entry['lb'], entry['reps']
        estimate = estimated_max(lb, reps)
        previous = self.by_weight.get(lb)
        won = {}
        if estimate and (self.best is None or estimate > self.best['estimate']):
            won['one_rm'] = estimate
            won['prior_rm'] = self.best['estimate'] if self.best else None
            self.best = dict(estimate=estimate, lb=lb, reps=reps, day=day)
        if previous is None or reps > previous['reps']:
            if previous:
                won['prior_reps'] = previous['reps']
            self.by_weight[lb] = dict(lb=lb, reps=reps, day=day)
        return won


def score_lifts(book, lifts, day, *, highlight=False, keys=None):
    for lift in lifts:
        key = lift['key']
        if not lift['sets'] or (keys is not None and key not in keys):
            continue
        record = book.setdefault(key, LiftRecords())
        peak = None
        for entry in lift['sets']:
            awards = record.count_set(entry, day)
            estimate = estimated_max(entry['lb'], entry['reps'])
            if estimate and (not peak or estimate > peak['estimate']):
                peak = dict(day=day, lb=entry['lb'], reps=entry['reps'], estimate=estimate)
            if highlight:
                entry['awards'] = awards
        if peak:
            record.recent.append(peak)


def record_book(finished, *, visible=(), keys=None, latest=None):
    book = {}
    displayed = {item.pk: item.lifts for item in visible}
    sessions = finished.order_by('finished_at', 'pk').values_list('pk', 'lifts', 'started_at', 'finished_at')
    for pk, lifts, day, ended in sessions.iterator(chunk_size=100):
        if latest is not None:
            for lift in lifts:
                if lift['sets']:
                    latest[lift['key']] = (lift['sets'], ended)
        score_lifts(book, displayed.get(pk, lifts), day, highlight=pk in displayed, keys=keys)
    return book


# DOC: workouts#exercise-summary
def performance_chart(record, *, current=False):
    if not record or not record.recent:
        return None
    points = [dict(item) for item in record.recent]
    values = [item['estimate'] for item in points]
    low, high = min(values), max(values)
    padding = max(1, (high - low) * .15)
    base, top = max(0, floor(low - padding)), ceil(high + padding)
    for index, item in enumerate(points):
        item['x'] = round(50 + 256 * index / (len(points) - 1)) if len(points) > 1 else 178
        item['y'] = round(16 + 104 * (top - item['estimate']) / (top - base))
    path = ' '.join(f"{item['x']},{item['y']}" for item in points)
    delta = values[-1] - values[-2] if len(points) > 1 else None
    return dict(points=points, latest=points[-1], first=points[0], path=path, current=current,
                delta=abs(delta) if delta is not None else None, higher=delta and delta > 0,
                ticks=[(16, top), (68, (top + base) / 2), (120, base)])
