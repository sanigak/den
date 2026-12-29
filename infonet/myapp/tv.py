"""DOC: den_tv#feed"""
import base64
from datetime import date, datetime, time, timedelta
from itertools import zip_longest
from functools import cache
import io
import json
import logging
import os
from pathlib import Path
import re
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db.models import Count, Prefetch
from django.http import JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_safe
from PIL import Image
from reportlab.graphics.barcode.qrencoder import QRCode, QRErrorCorrectLevel

from .home_library import bulletin
from .models import HouseholdProject, Item, MealPlan, ProjectComment, WorkoutTVShare
from .tv_gym import gym_wins
from .workouts import athlete_name
from .tv_program import make_program


LIMIT = 8 * 1024 * 1024
VENUE = re.compile(r'/assets/venues/(forest|market|momi|panorama|stadium)\.jpg')
PNG = re.compile(r'data:image/png;base64,iVBORw0KGgo[A-Za-z0-9+/]{10,24000}={0,2}')


def _text(value, limit):
    if not isinstance(value, str) or not value.isprintable() or not 1 <= len(value) <= limit:
        raise ValueError
    return value


def _link(value, limit):
    parts = urlsplit(_text(value, limit))
    if (parts.scheme != 'https' or not parts.hostname or parts.username is not None
            or parts.password is not None or '\\' in value or ' ' in value):
        raise ValueError
    return value


def _story(row, now):
    fields = bulletin(row, now)
    if fields['window'] != 'Eligible':
        return None
    card = {key: fields[key] for key in ('id', 'area', 'title', 'detail', 'notice', 'source')}
    card.update(kind='bulletin', desk=row['desk'], label=_text(row['label'], 40),
                expires_at=fields['expires_at'].isoformat())
    if row.get('link'):
        card['link'] = _link(row['link'], 480)
        if not PNG.fullmatch(row['qr']):
            raise ValueError
        card['qr'] = row['qr']
    elif row['desk'] != 'reminder':
        raise ValueError
    photo = row.get('photo')
    if photo and VENUE.fullmatch(photo['url']):
        card['photo'] = dict(url=photo['url'].replace('/assets/', '/static/den/tv/'),
                             alt=_text(photo['alt'], 180), credit=_text(photo['credit'], 140),
                             page=_link(photo['page'], 900))
    return card


def _extras(path, now):
    path = Path(path)
    if not path.is_absolute() or path.is_symlink() or not path.is_file():
        raise ValueError
    with path.open('rb') as stream:
        modified = os.fstat(stream.fileno()).st_mtime
        data = stream.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError
    payload = json.loads(data.decode('utf-8-sig'))
    if not isinstance(payload, dict) or payload.get('version') != 1:
        raise ValueError
    for key, limit in (('stories', 500), ('prep', 500), ('history', 5000)):
        if not isinstance(payload[key], list) or len(payload[key]) > limit:
            raise ValueError
    stories = [card for row in payload['stories'] if (card := _story(row, now))]
    rules = []
    for row in payload['prep']:
        days = row['days_before']
        recipe = str(row['recipe_id'])
        if type(days) is not int or not 0 <= days <= 6 or not re.fullmatch('[0-9]{1,19}', recipe):
            raise ValueError
        rules.append(dict(recipe_id=recipe, days_before=days, message=_text(row['message'], 140)))
    for row in payload['history']:
        lower, upper = (date.fromisoformat(row[key]) for key in ('lower', 'upper'))
        if lower > upper or not re.fullmatch('[0-9]{1,19}', row['id']):
            raise ValueError
    return stories, rules, modified


def _household(today):
    days = [today + timedelta(days=i) for i in range(9)]
    plans = {meal.date: meal for meal in MealPlan.objects.active().select_related('recipe').filter(
        date__range=(today, days[-1]))}
    meals = []
    for day in days:
        plan = plans.get(day)
        skip = bool(plan and plan.plan_type == 'skip')
        dish = plan.recipe if plan and not skip else None
        meals.append(dict(date=day.isoformat(), name=dish.name if dish else '',
                          recipe=str(dish.pk) if dish else '', skip=skip,
                          ingredients=dish.ingredients if dish else []))
    tasks = []
    projects = HouseholdProject.objects.filter(is_completed=False).defer('description').order_by('-created_at', '-pk')
    for item in projects:
        tasks.append(dict(name=item.name, urgency=item.urgency, priority=item.get_urgency_display(),
                          category=item.get_project_type_display(), assignees=item.assignees,
                          days=float(item.estimated_days) if item.estimated_days else None,
                          start=str(item.scheduled_start or ''), due=str(item.due_date or ''),
                          link=reverse('project_detail', args=[item.pk])))
    return dict(meals=meals, groceries=Item.objects.active().count(), projects=dict(tasks=tasks))


# DOC: den_tv#library
def _qr(url):
    code = QRCode(None, QRErrorCorrectLevel.M)
    code.addData(_link(url, 480))
    code.make()
    size = len(code.modules) + 8
    bitmap = Image.new('1', (size, size), 1)
    for y, row in enumerate(code.modules, 4):
        for x, dark in enumerate(row, 4):
            if dark:
                bitmap.putpixel((x, y), 0)
    output = io.BytesIO()
    bitmap.resize((size * 6, size * 6), Image.Resampling.NEAREST).save(output, 'PNG')
    return 'data:image/png;base64,' + base64.b64encode(output.getvalue()).decode('ascii')


@cache
def _library():
    directory = Path(__file__).parent
    decks = {}
    for kind, name in (('cat', 'cats'), ('scenery', 'scenery'), ('trivia', 'trivia'), ('guide', 'forest_hills')):
        rows = json.loads((directory / f'tv_{name}.json').read_text(encoding='utf-8'))
        if not isinstance(rows, list) or len(rows) < 3:
            raise ValueError
        decks[kind] = rows
    for row in decks['guide']:
        row['qr'] = _qr(row['link'])
    return decks


@require_safe
def library(request):
    return JsonResponse(_library(), json_dumps_params={'separators': (',', ':')})


# DOC: den_tv#running-order
def _schedule(meals, project, stories):
    guides, local, other = [], [], []
    for story in stories:
        if story['desk'] in ('event', 'place') and story['area'] == 'Forest Hills' and story['id'].startswith('fh-guide-'):
            guides.append(story)
        elif story['desk'] in ('event', 'place', 'deal'):
            local.append(story)
        else:
            other.append(story)
    first = local or other
    second = other if local else []
    split = len(first) > 1 and not second
    def desk(slot, pool, offset):
        return dict(kind='bulletin', slot=slot, options=pool,
                    stride=2 if split else 1, offset=offset if split else 0)
    return [meals, desk('discovery', first, 0), dict(kind='cat'),
            dict(kind='guide', options=guides), project,
            desk('headlines', first if split else second, 1),
            dict(kind='trivia'), dict(kind='scenery')]


# DOC: den_tv#wins
def _excerpt(value, limit):
    text = ' '.join(value.split())
    if len(text) <= limit:
        return text
    prefix = text[:limit - 1]
    boundary = prefix.rfind(' ')
    return (prefix[:boundary] if boundary > limit // 2 else prefix) + '…'


def _project_wins(now, zone):
    today = now.astimezone(zone).date()
    monday = datetime.combine(today - timedelta(days=today.weekday()), time.min, zone)
    comments = ProjectComment.objects.only('project_id', 'body', 'author').order_by('-created_at', '-pk')[:3]
    closed = HouseholdProject.objects.filter(is_completed=True, completed_at__range=(monday, now))
    closed = closed.annotate(comment_count=Count('comments')).order_by('-completed_at', '-pk')
    closed = closed.prefetch_related(Prefetch('comments', queryset=comments, to_attr='recent'))
    return [dict(kind='project-win', label='Project wins', title=_excerpt(item.name, 90),
                 detail=_excerpt(item.description, 155), category=item.get_project_type_display(),
                 date=item.completed_at.astimezone(zone).date().isoformat(), closed_by=item.completed_by,
                 assigned=_excerpt(', '.join(item.assignees), 80) if not item.completed_by else '',
                 comments=[dict(author=c.author, text=_excerpt(c.body, 120)) for c in item.recent],
                 comment_count=item.comment_count, link=reverse('project_detail', args=[item.pk]))
            for item in closed]


def _gym_wins(viewer, now, zone):
    if not viewer:
        return []
    shared = WorkoutTVShare.objects.exclude(athlete=viewer).order_by('athlete').values_list('athlete', flat=True)
    decks = []
    for athlete in [viewer, *shared]:
        try:
            decks.append(gym_wins(athlete, now, zone))
        except (ValueError, TypeError, KeyError, IndexError, OverflowError):
            logging.getLogger('den.audit').warning('tv_gym_unavailable')
    return [win for group in zip_longest(*decks) for win in group if win]


def lineup(now, *, expanded=False, viewer=None):
    zone = settings.DEN_DISPLAY_TIME_ZONE
    today = now.astimezone(ZoneInfo(zone)).date()
    warnings, stories, rules = [], [], []
    if settings.DEN_TV_FEED_FILE:
        try:
            stories, rules, modified = _extras(settings.DEN_TV_FEED_FILE, now)
            if now.timestamp() - modified > 20 * 60:
                warnings.append('Story updates delayed')
        except (OSError, ValueError, TypeError, KeyError, RecursionError, OverflowError):
            warnings.append('Story updates unavailable')
            logging.getLogger('den.audit').warning('tv_snapshot_unavailable')
    meals, project, cat, cactus = make_program(today, _household(today), rules)
    meals['link'] = reverse('meal_calendar')
    project['link'] = reverse('household_projects')
    cards = [meals, project, cat, cactus]
    if expanded:
        cards = _schedule(meals, project, stories)
        highlights = {'scenery': _project_wins(now, ZoneInfo(zone)), 'cat': _gym_wins(viewer, now, ZoneInfo(zone))}
        for slot in cards:
            if wins := highlights.get(slot['kind']):
                slot['wins'] = wins
    elif stories:
        local = [card for card in stories if card['desk'] in ('event', 'place', 'deal')]
        other = [card for card in stories if card['desk'] not in ('event', 'place', 'deal')]
        front = local or other
        discovery = dict(front[0], slot='discovery', options=front, fallback=cactus)
        last = cactus
        if local and other:
            variants = [entry for story in other for entry in (story, cactus)]
            last = dict(cactus, slot='station-break', options=variants, fallback=cactus)
        cards = [meals, discovery, cat, project, last]
    return dict(date=today.isoformat(), zone=zone, mode='Household', warnings=warnings,
                seconds=30, cards=cards, server_time=now.timestamp())


@require_safe
def player(request):
    return render(request, 'tv.html')


@require_safe
def program(request):
    expanded = request.GET.get('v') == '2'
    viewer = athlete_name(request) if expanded else None
    return JsonResponse(lineup(timezone.now(), expanded=expanded, viewer=viewer),
                        json_dumps_params={'separators': (',', ':')})
