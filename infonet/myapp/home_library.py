"""DOC: home_library"""
from datetime import UTC, datetime
import json
import os
from pathlib import Path
import re

from django.conf import settings
from django.core.paginator import EmptyPage, Paginator
from django.db.models import Q
from django.http import Http404
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_safe

from .models import Item, MealPlan, Recipe
from .security import InputError, positive_int


SECTIONS = {'tv': 'Den TV', 'groceries': 'Groceries', 'meals': 'Meals', 'recipes': 'Recipes'}
DESKS = {'event': 'Events', 'place': 'Places', 'deal': 'Deals', 'health-ai': 'Healthcare AI',
         'marketing': 'Marketing', 'reminder': 'Reminders'}
WINDOWS = ('Eligible', 'Expired', 'Upcoming')
EXPORT_BYTES = 4 * 1024 * 1024
MAX_BULLETINS = 5000
PAGE_SIZE = 20


# DOC: home_library#den-tv-snapshot
def bulletin(row, now):
    if not isinstance(row, dict):
        raise ValueError
    limits = {'id': 96, 'desk': 20, 'area': 32, 'title': 72, 'detail': 200, 'notice': 70, 'source': 60}
    card = {}
    for name, limit in limits.items():
        value = row.get(name, '')
        if not isinstance(value, str) or len(value) > limit or not value.isprintable():
            raise ValueError
        card[name] = value.strip()
        if name != 'area' and not card[name]:
            raise ValueError
    if not re.fullmatch('[a-z0-9][a-z0-9-]*', card['id']) or card['desk'] not in DESKS:
        raise ValueError
    card['desk'] = DESKS[card['desk']]
    for name in ('starts_at', 'expires_at', 'checked_at'):
        stamp = row.get(name)
        if not isinstance(stamp, str) or len(stamp) > 40:
            raise ValueError
        instant = datetime.fromisoformat(stamp)
        if timezone.is_naive(instant) or not 2 <= instant.year <= 9998:
            raise ValueError
        card[name] = instant.astimezone(UTC)
    if card['expires_at'] <= max(card['starts_at'], card['checked_at']):
        raise ValueError
    card['window'] = ('Upcoming' if now < card['starts_at'] else
                      'Expired' if now >= card['expires_at'] else 'Eligible')
    return card


def tv_snapshot(filename, query, window):
    path = Path(filename)
    if (not path.is_absolute() or path.anchor.startswith(('\\\\', '//'))
            or path.suffix.lower() != '.json' or path.is_symlink() or not path.is_file()):
        raise ValueError
    with path.open('rb') as stream:
        modified = datetime.fromtimestamp(os.fstat(stream.fileno()).st_mtime, UTC)
        data = stream.read(EXPORT_BYTES + 1)
    if len(data) > EXPORT_BYTES:
        raise ValueError
    rows = json.loads(data.decode('utf-8-sig'))
    if not isinstance(rows, list) or len(rows) > MAX_BULLETINS:
        raise ValueError
    now = timezone.now()
    match = query.casefold()
    cards = []
    seen = set()
    for row in rows:
        card = bulletin(row, now)
        if card['id'] in seen:
            raise ValueError
        seen.add(card['id'])
        if window and card['window'] != window:
            continue
        if match and not any(match in card[k].casefold()
                             for k in ('title', 'detail', 'notice', 'area', 'source', 'desk')):
            continue
        cards.append(card)
    cards.sort(key=lambda card: (card['starts_at'], card['id']), reverse=True)
    return cards, modified


# DOC: home_library#household-history
def archived(section, query):
    retained = ('removed_at', 'removed_by', 'removed_via')
    if section == 'groceries':
        rows = Item.objects.only(*retained, 'content', 'category')
        if query:
            rows = rows.filter(Q(content__icontains=query) | Q(category__icontains=query))
    elif section == 'meals':
        rows = MealPlan.objects.only(*retained, 'recipe_name', 'date', 'plan_type')
        if query:
            rows = rows.filter(Q(recipe_name__icontains=query) | Q(date__icontains=query)
                               | Q(plan_type__icontains=query))
    else:
        rows = Recipe.objects.only(*retained, 'name', 'protein_type', 'frequency', 'ingredients')
        if query:
            rows = rows.filter(Q(name__icontains=query) | Q(protein_type__icontains=query))
    return rows.filter(removed_at__isnull=False).order_by('-removed_at', '-pk')


# DOC: home_library#requests
@require_safe
def library(request):
    export = settings.DEN_TV_LIBRARY_FILE
    params = request.GET
    section = params.get('section', 'tv' if export else 'groceries')
    query = params.get('q', '').strip()
    window = params.get('window', '')
    if (set(params) - {'section', 'q', 'window', 'page'} or any(len(values) != 1 for _, values in params.lists())
            or section not in SECTIONS or len(params.get('q', '')) > 100 or not query.isprintable()
            or window and (section != 'tv' or window not in WINDOWS)):
        raise InputError('Choose a library section and a search up to 100 characters.')
    number = positive_int(params.get('page', '1'), 2_147_483_647)
    notice = ''
    modified = None
    if section != 'tv':
        rows = archived(section, query)
    elif not export:
        rows = []
        notice = 'Connect a Den TV bulletin export to browse the shared program here.'
    else:
        try:
            rows, modified = tv_snapshot(export, query, window)
        except (OSError, ValueError, TypeError, OverflowError, RecursionError):
            rows = []
            notice = 'Den could not read the bulletin export. Check the file or export the catalog again.'
    try:
        page = Paginator(rows, PAGE_SIZE).page(1 if notice else number)
    except EmptyPage:
        raise Http404 from None
    return render(request, 'control/library.html', {
        'sections': SECTIONS.items(), 'section': section, 'label': SECTIONS[section],
        'query': query, 'window': window, 'windows': WINDOWS, 'modified': modified,
        'notice': notice, 'page': page, 'zone': settings.DEN_DISPLAY_TIME_ZONE,
    })
