"""DOC: workouts#gym-wins"""
from datetime import datetime, time, timedelta

from django.db.models import F

from .models import Workout
from .training import CATALOG
from .workout_records import score_lifts
from .workouts import metrics


def _count(n, label):
    return f"{n:,} {label}{'' if n == 1 else 's'}"


def _card(day, award, title, metric, unit, detail):
    return dict(date=day.isoformat(), award=award, title=title, metric=str(metric), unit=unit, detail=detail)


def _records(day, lifts):
    for lift in lifts:
        exercise = CATALOG.get(lift['key'])
        if not exercise:
            continue
        for entry in lift['sets']:
            awards = entry['awards']
            load = f"{entry['lb']:g} {exercise.unit}"
            reps = entry['reps']
            if awards.get('prior_rm') is not None:
                old, new = awards['prior_rm'], awards['one_rm']
                places = 2 if round(old, 1) == round(new, 1) else 1
                previous, best = [f"{v:.{places}f}".rstrip('0').rstrip('.') for v in (old, new)]
                detail = f"{_count(reps, 'rep')} at {load} raised the estimated one-rep max from {previous} lb."
                yield _card(day, 'strength', exercise.name, best, 'lb', detail)
            if 'prior_reps' in awards:
                detail = f"Up from {_count(awards['prior_reps'], 'rep')} at {load}."
                yield _card(day, 'reps', exercise.name, reps, 'reps', detail)


def _streaks(days, today):
    latest = max(days)
    weeks = {day - timedelta(days=day.weekday()) for day in days}
    for dates, step, unit, title, cadence in (
        (days, 1, 'days', 'Daily streak', 'every day since'),
        (weeks, 7, 'weeks', 'Weekly streak', 'every week starting the week of'),
    ):
        first = max(dates)
        if step == 1 and (today - first).days > 1:
            continue
        if step == 7 and first != today - timedelta(days=today.weekday()):
            continue
        count = 1
        while first - timedelta(days=step) in dates:
            first -= timedelta(days=step)
            count += 1
        if count >= 2:
            detail = f"A workout {cadence} {first:%b} {first.day}, {first.year}."
            yield _card(latest, 'streak', title, count, unit, detail)


def gym_wins(athlete, now, zone):
    if not athlete:
        return []
    today = now.astimezone(zone).date()
    first = today - timedelta(days=6)
    midnight = datetime.combine(first, time.min, zone)
    finished = Workout.objects.filter(athlete=athlete, finished_at__lte=now, started_at__lte=F('finished_at'))
    if not finished.filter(finished_at__gte=midnight, started_at__gte=midnight).exists():
        return []

    book, records, times = {}, {}, {}
    days = set()
    sets = reps = sessions = 0
    history = finished.order_by('finished_at', 'pk').only('started_at', 'lifts')
    for workout in history.iterator(chunk_size=100):
        started = workout.started_at.astimezone(zone)
        day = started.date()
        if not any(lift['sets'] for lift in workout.lifts):
            continue
        days.add(day)
        score_lifts(book, workout.lifts, started, highlight=day >= first)
        if day < first:
            continue
        for card in _records(day, workout.lifts):
            key = card['award'], card['title']
            records.pop(key, None)
            records[key] = card
        stats = metrics(workout)
        sessions += 1
        sets += stats['count']
        reps += stats['reps']
        if started.hour < 7 or started.hour >= 21:
            early = started.hour < 7
            award = 'early' if early else 'late'
            if award in times:
                prior = times[award][0]
                if (early and started.time() > prior) or (not early and started.time() < prior):
                    continue
            title = 'Early start' if early else 'Late session'
            detail = f"Logged {_count(stats['count'], 'set')} and {_count(stats['reps'], 'rep')} in one session."
            clock = started.strftime('%I:%M').lstrip('0')
            times[award] = started.time(), _card(day, award, title, clock, 'AM' if early else 'PM', detail)

    if not sessions:
        return []
    cards = []
    for award in ('strength', 'reps'):
        cards.extend([card for card in reversed(records.values()) if card['award'] == award][:3])
    cards.extend(_streaks(days, today))
    cards.extend(card for _, card in times.values())
    active = sum(day >= first for day in days)
    detail = f"{_count(sets, 'set')} and {_count(reps, 'rep')} across {_count(sessions, 'session')}."
    cards.append(_card(max(days), 'attendance', 'Last seven days', active, 'day' if active == 1 else 'days', detail))
    return [dict(card, kind='gym-win', label='Gym wins', athlete=athlete) for card in cards]
