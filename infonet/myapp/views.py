from datetime import date, timedelta
import calendar
from zoneinfo import ZoneInfo

from django.shortcuts import render, redirect, get_object_or_404
from django.conf import settings
from django.contrib import messages
from django.http import Http404, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.db import transaction
from django.db.models import Count, F
from django.core.paginator import Paginator
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from myapp.models import CategoryChange, HouseholdProject, Item, ProjectComment, Recipe, MealPlan, addition_metadata
from myapp.forms import HouseholdProjectForm, ItemForm, ProjectCommentForm, RecipeForm
from myapp.device_identity import comment_identity
from myapp.scheduler import exchange_meals, generate_meal_plan, insert_skip_day, set_manual_override
from myapp.security import (InputError, ensure_capacity,
                            parse_date, positive_int, valid_range)
from myapp.grocery_ai import categorize_unmatched, classification_fields
from myapp.grocery_rules import AISLES, OTHER
from myapp.shopping_pdf import shopping_pdf


PROJECT_COLUMNS = (
    ('name', 'Project'), ('type', 'Type'), ('urgency', 'Urgency'),
    ('scheduled_start', 'Scheduled start'), ('estimated_days', 'Estimated time'),
    ('assignees', 'Assignees'), ('due_date', 'Due date'), ('overdue', 'Overdue'), ('comment_count', 'Comments'),
)
RECIPE_COLUMNS = (('name', 'Recipe'), ('protein', 'Protein'), ('frequency', 'Rotation frequency'),
                  ('ingredients', 'Ingredients'), ('added_by', 'Added by'), ('created_at', 'Date added'))
SHOPPING_COLUMNS = (('content', 'Item'), ('category', 'Category'), ('created_at', 'Date & time added'))


@require_http_methods(['GET', 'HEAD'])
def about(request):
    return render(request, 'about.html')

@require_http_methods(['GET', 'HEAD'])
def services(request):
    return render(request, 'services.html')

@require_http_methods(['GET', 'HEAD'])
def contact(request):
    return render(request, 'contact.html')

@require_http_methods(['GET', 'HEAD'])
def index(request):
    return render(request, 'index.html')


# DOC: household_projects#request-flow
@require_http_methods(['GET', 'HEAD', 'POST'])
def household_projects(request, project_id=None):
    project = None
    if request.method == 'POST':
        with transaction.atomic():
            if project_id is not None:
                project = get_object_or_404(HouseholdProject, pk=project_id)
            form = HouseholdProjectForm(request.POST, instance=project)
            if form.is_valid():
                if project is None:
                    ensure_capacity(HouseholdProject.objects, 1, 2000)
                saved_project = form.save()
                messages.success(request, 'Project updated.' if project else 'Project added.')
                url = reverse('household_projects')
                if saved_project.is_completed:
                    url += '?status=completed'
                return redirect(url)
    else:
        if project_id is not None:
            project = get_object_or_404(HouseholdProject, pk=project_id)
        form = HouseholdProjectForm(instance=project)

    status = request.GET.get('status', 'completed' if project and project.is_completed else 'active')
    if status not in ('active', 'completed', 'all'):
        status = 'active'
    projects = HouseholdProject.objects.annotate(comment_count=Count('comments')).order_by(
        F('scheduled_start').desc(nulls_last=True), '-created_at', '-pk',
    )
    active_count = projects.filter(is_completed=False).count()
    completed_count = projects.filter(is_completed=True).count()
    if status != 'all':
        projects = projects.filter(is_completed=(status == 'completed'))
    today = _household_today()
    for row in projects:
        row.overdue = bool(not row.is_completed and row.due_date and row.due_date < today)
    return render(request, 'projects/project_list.html', {
        'form': form, 'editing_project': project, 'projects': projects, 'status': status,
        'active_count': active_count, 'completed_count': completed_count, 'columns': PROJECT_COLUMNS,
        'filter_columns': PROJECT_COLUMNS[1:-1],
    })


# DOC: household_projects#comments
@require_http_methods(['GET', 'HEAD'])
def project_detail(request, project_id):
    project = get_object_or_404(HouseholdProject, pk=project_id)
    return _project_thread(request, project, ProjectCommentForm())


def _project_thread(request, project, form, status=200, error=''):
    paginator = Paginator(project.comments.all(), 50)
    page = paginator.get_page(request.GET.get('page', paginator.num_pages))
    return render(request, 'projects/project_detail.html', {
        'project': project, 'comment_form': form, 'comment_page': page,
        'comment_identity': comment_identity(request), 'comment_error': error,
        'display_time_zone': settings.DEN_DISPLAY_TIME_ZONE,
    }, status=status)


@require_POST
def project_add_comment(request, project_id):
    project = get_object_or_404(HouseholdProject, pk=project_id)
    form = ProjectCommentForm(request.POST)
    identity = comment_identity(request)
    if identity is None:
        return _project_thread(request, project, form, 403,
            'Your device could not be identified. Connect Tailscale and try again in a minute.')
    if not form.is_valid():
        return _project_thread(request, project, form, 400)
    with transaction.atomic():
        project = get_object_or_404(HouseholdProject, pk=project_id)
        if project.comments.count() >= 200 or ProjectComment.objects.count() >= 10000:
            return _project_thread(request, project, form, 400, 'The comment limit has been reached.')
        comment = ProjectComment.objects.create(project=project, body=form.cleaned_data['body'],
            author=identity.author, device_id=identity.device_id)
        page = (project.comments.count() + 49) // 50
    messages.success(request, 'Comment added.')
    return redirect(reverse('project_detail', args=[project.pk]) + f'?page={page}#comment-{comment.pk}')


# DOC: household_projects#completion-records
@require_POST
@transaction.atomic
def project_set_completion(request, project_id):
    project = get_object_or_404(HouseholdProject, pk=project_id)
    completed = request.POST.get('is_completed')
    if completed not in ('true', 'false'):
        return HttpResponseBadRequest('is_completed must be true or false.')
    closing = completed == 'true'
    if project.is_completed != closing:
        identity = comment_identity(request) if closing else None
        project.is_completed = closing
        project.completed_at = timezone.now() if closing else None
        project.completed_by = identity.author if identity else ''
        project.save(update_fields=['is_completed', 'completed_at', 'completed_by'])
    messages.success(request, 'Project completed.' if project.is_completed else 'Project reopened.')
    return redirect('household_projects')


@require_POST
def project_delete(request, project_id):
    project = get_object_or_404(HouseholdProject, pk=project_id)
    project.delete()
    messages.success(request, 'Project deleted.')
    return redirect('household_projects')


# Shopping List views

def _household_today():
    return timezone.localdate(timezone=ZoneInfo(settings.DEN_DISPLAY_TIME_ZONE))


def _ordered_shopping_items():
    aisle_order = {aisle: index for index, aisle in enumerate(AISLES)}
    items = list(Item.objects.active().order_by('created_at', 'pk'))
    for item in items:
        item.category_order = aisle_order.get(item.category, aisle_order[OTHER])
    return sorted(items, key=lambda item: item.category_order)


def _shopping_export(items):
    """DOC: shopping_list#export"""
    today = _household_today()
    response = HttpResponse(shopping_pdf(items, today), content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="shopping_list_{today.isoformat()}.pdf"'
    return response


@require_http_methods(['GET', 'HEAD', 'POST'])
def shopping_list(request):
    if request.method == 'POST':
        form = ItemForm(request.POST)
        if form.is_valid():
            content = form.cleaned_data['content']
            metadata = addition_metadata(Item.AddedVia.MANUAL, comment_identity(request))
            with transaction.atomic():
                ensure_capacity(Item.objects.active(), 1, 2000)
                item = Item.objects.create(content=content, **classification_fields(content), **metadata)
            categorize_unmatched([(item, item.content)])
            return redirect('shopping_list')
    else:
        form = ItemForm()
    return render(request, 'shopping_list.html', {'form': form, 'items': _ordered_shopping_items(),
        'columns': SHOPPING_COLUMNS, 'aisles': AISLES, 'display_time_zone': settings.DEN_DISPLAY_TIME_ZONE})


# DOC: shopping_list#category-corrections
@require_POST
def shopping_category(request, item_id):
    aisle = request.POST.get('category')
    if aisle not in AISLES:
        raise InputError('Choose a listed aisle.')
    identity = comment_identity(request)
    with transaction.atomic():
        item = get_object_or_404(Item.objects.active(), pk=item_id)
        if item.category != aisle or (item.classification == Item.Classification.PENDING
                                      and not item.category_changes.exists()):
            CategoryChange.objects.create(item=item, old_category=item.category, new_category=aisle,
                                          changed_by=identity.author if identity else '',
                                          device_id=identity.device_id if identity else '')
            item.category = aisle
            item.save(update_fields=['category'])
    return redirect('shopping_list')


@require_POST
def shopping_delete(request, item_id):
    if not Item.objects.filter(pk=item_id).archive(Item.RemovedVia.REMOVE, comment_identity(request)):
        raise Http404
    return redirect('shopping_list')


@require_http_methods(['GET', 'HEAD'])
def shopping_download(request):
    """DOC: shopping_list#export"""
    content = '\n'.join(item.content for item in _ordered_shopping_items())
    response = HttpResponse(content, content_type='text/plain; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="shopping_list_{_household_today().isoformat()}.txt"'
    return response


@require_POST
def shopping_clear(request):
    Item.objects.archive(Item.RemovedVia.CLEAR, comment_identity(request))
    return redirect('shopping_list')


@require_POST
def shopping_download_and_clear(request):
    """DOC: shopping_list#export"""
    identity = comment_identity(request)
    with transaction.atomic():
        items = _ordered_shopping_items()
        if not items:
            return JsonResponse({'error': 'Shopping list is empty.'}, status=400)
        response = _shopping_export(items)
        Item.objects.filter(pk__in=[item.pk for item in items]).archive(Item.RemovedVia.EXPORT_CLEAR, identity)
    return response


@require_POST
def shopping_smart_export(request):
    """DOC: shopping_list#export"""
    items = _ordered_shopping_items()
    if not items:
        return JsonResponse({'error': 'Shopping list is empty.'}, status=400)

    return _shopping_export(items)


# Recipe views

@require_http_methods(['GET', 'HEAD'])
def recipe_list(request):
    recipes = Recipe.objects.active().order_by('name', 'pk')
    return render(request, 'recipes/recipe_list.html', {'recipes': recipes, 'columns': RECIPE_COLUMNS,
                  'filter_columns': RECIPE_COLUMNS[1:], 'display_time_zone': settings.DEN_DISPLAY_TIME_ZONE})


@require_http_methods(['GET', 'HEAD', 'POST'])
def recipe_create(request):
    if request.method == 'POST':
        form = RecipeForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                ensure_capacity(Recipe.objects.active(), 1, 500)
                recipe = form.save(commit=False)
                metadata = addition_metadata('manual', comment_identity(request))
                for key, value in metadata.items():
                    setattr(recipe, key, value)
                recipe.save()
            return redirect('recipe_list')
    else:
        form = RecipeForm()
    return render(request, 'recipes/recipe_form.html', {'form': form, 'title': 'Add Recipe'})


@require_http_methods(['GET', 'HEAD', 'POST'])
def recipe_edit(request, recipe_id):
    if request.method == 'POST':
        with transaction.atomic():
            recipe = get_object_or_404(Recipe.objects.active(), id=recipe_id)
            form = RecipeForm(request.POST, instance=recipe)
            if form.is_valid():
                identity = comment_identity(request)
                recipe.edited_at = timezone.now()
                recipe.edited_by = identity.author if identity else ''
                recipe.edited_device_id = identity.device_id if identity else ''
                form.save()
                return redirect('recipe_list')
    else:
        recipe = get_object_or_404(Recipe.objects.active(), id=recipe_id)
        form = RecipeForm(instance=recipe)
    return render(request, 'recipes/recipe_form.html', {'form': form, 'title': 'Edit Recipe', 'recipe': recipe})


@require_POST
def recipe_delete(request, recipe_id):
    identity = comment_identity(request)
    with transaction.atomic():
        recipe = get_object_or_404(Recipe.objects.active(), id=recipe_id)
        MealPlan.objects.filter(recipe=recipe).archive(MealPlan.RemovedVia.RECIPE_DELETE, identity)
        Recipe.objects.filter(pk=recipe.pk).archive('delete', identity)
    return redirect('recipe_list')


# Meal Planner views

@require_http_methods(['GET', 'HEAD'])
def meal_calendar(request):
    """Display the meal planning calendar for a single month."""
    today = _household_today()

    try:
        year = positive_int(request.GET.get('year', today.year), 2100)
        month = positive_int(request.GET.get('month', today.month), 12)
        parse_date(f'{year:04d}-{month:02d}-01')
    except (ValueError, TypeError):
        raise InputError('Enter a valid month between 1900 and 2100.') from None

    month_date = date(year, month, 1)
    month_end = month_date.replace(day=calendar.monthrange(year, month)[1])
    grid_start = month_date - timedelta(days=(month_date.weekday() + 1) % 7)
    final_week = grid_start + timedelta(weeks=5)
    has_six_weeks = final_week <= month_end
    default_window = 'last' if final_week <= today <= month_end else 'first'
    show_last = has_six_weeks and request.GET.get('weeks', default_window) == 'last'
    other_start = grid_start if show_last else final_week
    if show_last:
        grid_start += timedelta(weeks=1)
    grid_end = grid_start + timedelta(days=34)
    plans = MealPlan.objects.active().filter(date__range=(grid_start, grid_end)).select_related('recipe')
    meal_plans = {plan.date: plan for plan in plans}
    days = []
    for offset in range(35):
        day = grid_start + timedelta(days=offset)
        days.append({'day': day.day, 'date': day, 'outside': day.month != month,
                     'is_today': day == today, 'is_past': day < today,
                     'editable': day >= today and 1900 <= day.year <= 2100, 'meal_plan': meal_plans.get(day)})
    weeks = [days[index:index + 7] for index in range(0, 35, 7)]

    if month == 1:
        prev_year, prev_month = year - 1, 12
    else:
        prev_year, prev_month = year, month - 1

    if month == 12:
        next_year, next_month = year + 1, 1
    else:
        next_year, next_month = year, month + 1

    recipes = Recipe.objects.active().order_by('name')

    context = {
        'year': year,
        'month': month,
        'month_name': calendar.month_name[month],
        'weeks': weeks,
        'has_six_weeks': has_six_weeks, 'window': 'last' if show_last else 'first',
        'other_window': 'first' if show_last else 'last',
        'other_start': max(other_start, month_date), 'other_end': min(other_start + timedelta(days=6), month_end),
        'proteins': Recipe.PROTEIN_CHOICES,
        'today': today,
        'month_start': month_date,
        'month_end': month_end,
        'prev_year': prev_year,
        'prev_month': prev_month,
        'next_year': next_year,
        'next_month': next_month,
        'has_previous': (year, month) != (1900, 1),
        'has_next': (year, month) != (2100, 12),
        'recipes': recipes,
        'has_recipes': recipes.exists(),
    }
    return render(request, 'planner/calendar.html', context)


@require_POST
def meal_regenerate(request):
    """Regenerate meal plans from a given date. Preserves manual overrides
    and skip days; only 'generated' plans get replaced."""
    num_days = positive_int(request.POST.get('num_days', 60), 365)
    start_date = parse_date(request.POST.get('start_date', _household_today().isoformat()))
    generate_meal_plan(start_date, num_days, comment_identity(request))

    return redirect('meal_calendar')


@require_POST
def meal_swap(request):
    """Exchange two planned dates or pin a selected recipe."""
    meal_date = parse_date(request.POST.get('date'))
    url = _calendar_return(request)
    identity = comment_identity(request)
    with transaction.atomic():
        if 'target_date' in request.POST:
            target = parse_date(request.POST['target_date'])
            if min(target, meal_date) < _household_today():
                raise InputError('Choose today or a future meal to swap.')
            exchange_meals(meal_date, target, positive_int(request.POST.get('entry_id'), 9223372036854775807), identity)
        else:
            recipe_id = positive_int(request.POST.get('recipe_id'), 9223372036854775807)
            recipe = get_object_or_404(Recipe.objects.active(), id=recipe_id)
            set_manual_override(meal_date, recipe, identity)

    return redirect(url)


def _calendar_return(request):
    if 'calendar_month' not in request.POST:
        return reverse('meal_calendar')
    month = parse_date(request.POST['calendar_month'])
    query = {'year': month.year, 'month': month.month}
    if request.POST.get('weeks') in ('first', 'last'):
        query['weeks'] = request.POST['weeks']
    return reverse('meal_calendar', query=query)


@require_POST
def meal_skip(request):
    """Insert a skip day (eating out, etc.)."""
    skip_date = parse_date(request.POST.get('date'))
    url = _calendar_return(request)
    insert_skip_day(skip_date, comment_identity(request))

    return redirect(url)


# DOC: meal_planner#clear-meals
@require_POST
def meal_clear(request):
    scope = request.POST.get('scope')
    plans = MealPlan.objects.all()
    if scope == MealPlan.RemovedVia.RANGE:
        start = parse_date(request.POST.get('start_date'))
        end = parse_date(request.POST.get('end_date'))
        if end < start:
            raise InputError('The end date must be on or after the start date.')
        plans = plans.filter(date__range=(start, end))
    elif scope == MealPlan.RemovedVia.FUTURE:
        plans = plans.filter(date__gt=_household_today())
    elif scope != MealPlan.RemovedVia.ALL:
        raise InputError('Choose which meals to remove.')

    url = _calendar_return(request)
    count = plans.archive(scope, comment_identity(request))
    if count:
        label = 'calendar entry' if count == 1 else 'calendar entries'
        messages.success(request, f'Removed {count} {label}.')
    else:
        messages.info(request, 'No planned meals or skip days matched.')
    return redirect(url)


@require_POST
def meal_add_to_shopping(request):
    """Add ingredients from meals in a date range to the shopping list."""
    start = parse_date(request.POST.get('start_date'))
    end = parse_date(request.POST.get('end_date'))
    valid_range(start, (end - start).days + 1)
    metadata = addition_metadata(Item.AddedVia.PLANNER, comment_identity(request))
    with transaction.atomic():
        meals = MealPlan.objects.active().filter(date__range=(start, end), recipe__isnull=False).select_related('recipe')
        ingredients = {f'{name} ({meal.recipe.name})': name for meal in meals for name in meal.recipe.ingredients}
        active = Item.objects.active()
        additions = sorted(ingredients.keys() - set(active.values_list('content', flat=True)))
        if any(len(content) > 500 for content in additions):
            raise InputError('An ingredient with its recipe name exceeds 500 characters.')
        ensure_capacity(active, len(additions), 2000)
        items = Item.objects.bulk_create([
            Item(content=content, **classification_fields(ingredients[content]), **metadata)
            for content in additions
        ])
    categorize_unmatched((item, ingredients[item.content]) for item in items)
    return redirect('shopping_list')
