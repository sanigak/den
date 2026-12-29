"""DOC: workouts#requests"""
import json
import re

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST, require_safe

from .device_identity import comment_identity
from .lift_guides import GUIDES
from .models import Workout, WorkoutTVShare
from .security import InputError, positive_int
from .training import (CATALOG, DEFAULT_MINUTES, MAX_LB, MAX_REPS, MAX_SETS, PLANS, TIMING_BY_SIZE,
                       TIMINGS, WORK_SETS, next_slot, plan_keys, plan_lift, plan_summary, recent_lifts,
                       swap_groups, target)
from .workout_records import estimated_max, performance_chart, record_book, score_lifts


def athlete_name(request):
    if settings.DEN_ENV == 'development' and not settings.DEN_DEVICE_MAP_FILE:
        return 'Demo'
    identity = comment_identity(request)
    return identity.author if identity else None


def require_athlete(request):
    athlete = athlete_name(request)
    if not athlete:
        raise PermissionDenied
    return athlete


def plan_timing(data):
    minutes = positive_int(data.get('minutes', DEFAULT_MINUTES), max(TIMINGS))
    if minutes not in TIMINGS:
        raise InputError('Choose a workout duration in 30-minute increments.')
    return TIMINGS[minutes]


# DOC: workouts#form-guides
@require_safe
def form_guide(request, key):
    if not athlete_name(request):
        return redirect('workouts')
    if key not in GUIDES or key not in CATALOG:
        raise Http404
    data = request.GET
    back = reverse('workouts')
    if 'slot' in data:
        slot = positive_int(data['slot'], max(TIMING_BY_SIZE))
        back += f'?slot={slot}'
        if 'edit' in data:
            back += '&edit=' + str(positive_int(data['edit'], MAX_SETS))
        elif data.get('summary') == '1':
            back += '&summary=1'
    elif data.get('focus') in PLANS:
        focus = data['focus']
        mix = positive_int(data.get('mix', '1'), len(PLANS[focus]))
        back += f'?focus={focus}&mix={mix}'
        if 'minutes' in data:
            back += f'&minutes={plan_timing(data).minutes}'
    return render(request, 'workouts/guide.html', dict(key=key, exercise=CATALOG[key], guide=GUIDES[key], back=back))


def completed(workouts):
    return workouts.exclude(finished_at=None).order_by('-finished_at', '-pk')


def plan_options(data, finished):
    last = finished.first()
    default = {'push': 'pull', 'pull': 'legs', 'legs': 'push'}.get(last.focus if last else None, 'push')
    focus = data.get('focus', default)
    if focus not in PLANS:
        raise InputError('Choose a workout focus.')
    mixes = len(PLANS[focus])
    previous = finished.filter(focus=focus).first()
    mix = (previous.mix + 1) % mixes if previous else 0
    if 'mix' in data:
        mix = positive_int(data['mix'], mixes) - 1
    return focus, mix, last, plan_timing(data)


def planned_lifts(focus, mix, timing, finished):
    latest = recent_lifts(finished)
    lifts = [plan_lift(key, latest) for key in plan_keys(focus, mix, timing)]
    return lifts, latest


def rows(lifts):
    timing = TIMING_BY_SIZE.get(len(lifts), TIMINGS[DEFAULT_MINUTES])
    return [dict(lift, exercise=CATALOG[lift['key']], slot=i + 1,
                 rest=timing.rest_seconds(i), complete=len(lift['sets']) >= WORK_SETS)
            for i, lift in enumerate(lifts)]


def metrics(workout):
    sets = [s for lift in workout.lifts for s in lift['sets']]
    return {'count': len(sets), 'reps': sum(s['reps'] for s in sets),
            'total': sum(max(WORK_SETS, len(lift['sets'])) for lift in workout.lifts)}


def active_context(data, workout, finished):
    lifts = rows(workout.lifts)
    busy = {lift['key'] for lift in lifts}
    latest = {}
    book = record_book(finished, keys=busy, latest=latest)
    for lift in lifts:
        if lift['lb'] is None:
            suggestion = plan_lift(lift['key'], latest)
            if suggestion['lb'] is not None:
                lift.update(lb=suggestion['lb'], reason=suggestion['reason'])
            elif lift['sets']:
                lift.update(lb=lift['sets'][-1]['lb'], reason='Using your last set today. Adjust as needed.')
    score_lifts(book, lifts, workout.started_at, highlight=True)
    index = next_slot(lifts)
    if 'slot' in data:
        index = positive_int(data['slot'], len(lifts)) - 1
    last_at, rest = max(((s['at'], lift['rest']) for lift in lifts for s in lift['sets']), default=(0, 0))
    context = dict(workout=workout, lifts=lifts, timing=TIMING_BY_SIZE.get(len(lifts)),
                   rest_until=last_at + rest * 1000, **metrics(workout))
    for item in lifts:
        item['star'] = any(entry['awards'].get('one_rm') for entry in item['sets'])
        item['rep_pr'] = any(entry['awards'].get('prior_reps') for entry in item['sets'])
    if index is None:
        return context
    lift = lifts[index]
    sets = lift['sets']
    edit = positive_int(data['edit'], len(sets)) if 'edit' in data else None
    record = book.get(lift['key'])
    context.update(current=lift, edit=edit, personal_best=record.best if record else None,
                   latest_set=sets[-1] if sets and not edit else None)
    if data.get('summary') == '1' and not edit and sets and (lift['complete'] or lift['skipped']):
        following = next_slot(lifts, index)
        qualified = any(estimated_max(s['lb'], s['reps']) for s in sets)
        context.update(summary=True, max_sets=MAX_SETS, upcoming=lifts[following] if following is not None else None,
                       chart=performance_chart(record, current=qualified))
        if not lift['complete'] or len(sets) >= MAX_SETS:
            return context

    weight = sets[edit - 1]['lb'] if edit else lift['lb']
    active = edit or (len(sets) + 1 if len(sets) < MAX_SETS else None)
    numbers = [active] if context.get('summary') else range(1, max(WORK_SETS, len(sets), active or 0) + 1)
    sheet = [dict(number=i, active=i == active, entry=sets[i - 1] if i <= len(sets) else None)
             for i in numbers]
    best_reps = {f'{lb:g}': item['reps'] for lb, item in record.by_weight.items()} if record else {}
    loads = record.winning_loads() if record else []
    choices = []
    if not sets:
        for label, keys in swap_groups(lift['key'], busy):
            if keys:
                choices.append((label, [(key, CATALOG[key], plan_lift(key, latest)['lb']) for key in keys]))
    context.update(sheet=sheet, weight=weight, active_number=active, best_reps=json.dumps(best_reps),
                   winning_loads=json.dumps(loads), previous=latest.get(lift['key'], ([],))[0],
                   choices=choices, max_lb=MAX_LB, max_reps=MAX_REPS)
    return context


@require_safe
def dashboard(request):
    athlete = athlete_name(request)
    context = dict(athlete=athlete, work_sets=WORK_SETS, zone=settings.DEN_DISPLAY_TIME_ZONE)
    if athlete:
        workouts = Workout.objects.filter(athlete=athlete)
        active = workouts.filter(finished_at=None).first()
        finished = completed(workouts)
        if active:
            context.update(active_context(request.GET, active, finished))
        else:
            focus, mix, last, timing = plan_options(request.GET, finished)
            lifts, latest = planned_lifts(focus, mix, timing, finished)
            for item in lifts:
                item['estimated'] = item['key'] not in latest and item['lb'] is not None
            context.update(focus=focus, title=Workout.Focus(focus).label, focuses=Workout.Focus.choices,
                           summary=plan_summary(focus, timing), timing=timing, durations=TIMINGS.keys(),
                           mix=mix + 1, alternate=(mix + 1) % len(PLANS[focus]) + 1, last=last,
                           lifts=rows(lifts), total=len(lifts) * WORK_SETS)
    return render(request, 'workouts/dashboard.html', context)


def stale():
    return HttpResponse('Your workout changed. Reload Fitness to see the latest sets.',
                        content_type='text/plain', status=409)


@require_POST
@transaction.atomic
def start(request):
    athlete = require_athlete(request)
    workouts = Workout.objects.filter(athlete=athlete)
    if workouts.filter(finished_at=None).exists():
        return redirect('workouts')
    finished = completed(workouts)
    focus, mix, last, timing = plan_options(request.POST, finished)
    if request.POST.get('last', '') != (str(last.pk) if last else ''):
        return stale()
    if workouts.count() >= 5000:
        raise InputError('Workout history is full. No sessions were removed.')
    lifts, _ = planned_lifts(focus, mix, timing, finished)
    Workout.objects.create(athlete=athlete, focus=focus, mix=mix, lifts=lifts)
    return redirect('workouts')


def read_set(data, *, default_reps=None):
    raw = data.get('lb', '')
    if not re.fullmatch(r'[0-9]{1,4}(?:\.[05])?', raw) or float(raw) > MAX_LB:
        raise InputError('Enter 0 to 2,000 lb in whole or half pounds.')
    reps = data.get('reps', '')
    return dict(lb=float(raw), reps=positive_int(default_reps if reps == '' else reps, MAX_REPS))


def change_lift(workout, finished, data):
    index = positive_int(data.get('slot'), len(workout.lifts)) - 1
    lift = workout.lifts[index]
    sets = lift['sets']
    action = data.get('action')
    if action == 'log':
        if len(sets) >= MAX_SETS:
            raise InputError('This exercise already has eight sets.')
        entry = read_set(data, default_reps=lift['reps'])
        sets.append(dict(entry, at=int(timezone.now().timestamp() * 1000)))
        lift['skipped'] = False
    elif action in ('edit', 'remove'):
        number = positive_int(data.get('number'), len(sets)) - 1
        if action == 'edit':
            sets[number].update(read_set(data))
        else:
            sets.pop(number)
            lift['skipped'] = False
    elif action == 'swap':
        key = data.get('key')
        if sets or key not in CATALOG or any(other['key'] == key for other in workout.lifts):
            raise InputError('Choose an unused exercise before logging sets.')
        workout.lifts[index] = plan_lift(key, recent_lifts(finished))
    elif action == 'skip' and len(sets) < WORK_SETS:
        lift['skipped'] = True
        if not sets:
            return next_slot(workout.lifts, index)
    else:
        raise InputError('Unknown workout action.')
    return index


@require_POST
@transaction.atomic
def update(request, workout_id):
    workouts = Workout.objects.filter(athlete=require_athlete(request))
    workout = get_object_or_404(workouts, pk=workout_id)
    data = request.POST
    if workout.finished_at or data.get('revision') != str(workout.revision):
        return stale()
    action = data.get('action')
    if action == 'discard':
        if any(lift['sets'] for lift in workout.lifts):
            raise InputError('Finish the workout to keep your sets.')
        workout.delete()
        return redirect('workouts')
    if action == 'finish':
        if not any(lift['sets'] for lift in workout.lifts):
            raise InputError('Log a set before finishing.')
        workout.finished_at = timezone.now()
        url = reverse('workout_history') + '?saved=' + str(workout.pk)
    else:
        index = change_lift(workout, completed(workouts), data)
        url = reverse('workouts')
        if index is not None:
            url += '?slot=' + str(index + 1)
            lift = workout.lifts[index]
            if lift['sets'] and (len(lift['sets']) >= WORK_SETS or lift['skipped']):
                url += '&summary=1'
    workout.revision += 1
    workout.save(update_fields=['revision', 'lifts', 'finished_at'])
    return redirect(url)


def lift_progress(finished, key):
    if key not in CATALOG:
        raise InputError('Choose a lift in your workout history.')
    points = []
    for workout in finished.only('lifts', 'started_at').iterator(chunk_size=100):
        for lift in workout.lifts:
            if lift['key'] == key and lift['sets']:
                best = max(lift['sets'], key=lambda entry: (entry['lb'], entry['reps']))
                points.append(dict(day=workout.started_at, lb=best['lb'], reps=best['reps'], sets=lift['sets']))
        if len(points) == 8:
            break
    peak = max((point['lb'] for point in points), default=0)
    record = record_book(finished, keys={key}).get(key)
    weights = sorted(record.by_weight.values(), key=lambda item: -item['lb']) if record else []
    return dict(exercise=CATALOG[key], points=points, scale=peak or 1,
                personal_best=record.best if record else None, weights=weights, chart=performance_chart(record))


# DOC: workouts#sharing-gym-wins
@require_POST
@transaction.atomic
def share_wins(request):
    athlete = require_athlete(request)
    choice = request.POST.getlist('share')
    if choice == ['on']:
        WorkoutTVShare.objects.get_or_create(athlete=athlete)
    elif choice == ['off']:
        WorkoutTVShare.objects.filter(athlete=athlete).delete()
    else:
        raise InputError('Choose whether to share gym wins.')
    return redirect('workout_history')


@require_safe
def history(request):
    athlete = athlete_name(request)
    if not athlete:
        return redirect('workouts')
    finished = completed(Workout.objects.filter(athlete=athlete))
    context = dict(athlete=athlete, saved=request.GET.get('saved'), zone=settings.DEN_DISPLAY_TIME_ZONE)
    if 'lift' in request.GET:
        context.update(lift_progress(finished, request.GET['lift']))
        return render(request, 'workouts/history.html', context)
    if request.GET.get('records') == '1':
        book = record_book(finished)
        records = [dict(key=key, exercise=CATALOG[key], best=record.best, loads=len(record.by_weight))
                   for key, record in book.items()]
        records.sort(key=lambda item: item['exercise'].name)
        return render(request, 'workouts/history.html', dict(context, show_records=True, records=records))
    page = Paginator(finished, 10).get_page(request.GET.get('page'))
    record_book(finished, visible=page)
    for workout in page:
        workout.stats = metrics(workout)
        workout.minutes = int((workout.finished_at - workout.started_at).total_seconds() // 60)
        workout.entries = [item for item in rows(workout.lifts) if item['sets']]
        awards = [entry['awards'] for item in workout.entries for entry in item['sets']]
        workout.stars = sum('one_rm' in result for result in awards)
        workout.rep_prs = sum('prior_reps' in result for result in awards)
        if page.number == 1 and workout == page[0]:
            for item in workout.entries:
                lb, reps, reason = target(item['exercise'], item['sets'], workout.finished_at)
                item.update(next_lb=lb, next_reps=reps, next_reason=reason)
    context['sharing_wins'] = WorkoutTVShare.objects.filter(athlete=athlete).exists()
    return render(request, 'workouts/history.html', dict(context, page=page))
