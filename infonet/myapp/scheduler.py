import random
from datetime import timedelta

from django.db import transaction
from django.db.models import Q

from .models import Recipe, MealPlan, addition_metadata
from .security import InputError, valid_date, valid_range


def _build_deck(recipes):
    """
    Build one shuffled "cycle": every recipe appears `frequency` times.
    The full-cycle invariant (deal the whole deck before anything repeats)
    is enforced simply by exhausting the deck before reshuffling.
    """
    deck = []
    for recipe in recipes:
        deck.extend([recipe] * max(1, recipe.frequency or 1))
    random.shuffle(deck)
    return deck


def _draw(deck, last_recipe=None, avoid_recipe=None):
    """
    Draw a card from the deck, relaxing constraints in order of expendability:

      1. not yesterday's recipe, not tomorrow's pinned recipe,
         AND a different protein than yesterday
      2. drop the protein preference
      3. drop the tomorrow-pin avoidance
      4. take the top card (single-recipe library, or a deck whose only
         remaining cards violate everything -- degrade, don't crash)

    "Not the same recipe as yesterday" is the last constraint standing.
    """
    relaxation_levels = [
        (True, True),    # protein variety + next-day pin both enforced
        (False, True),   # protein preference dropped
        (False, False),  # only identity-vs-yesterday enforced
    ]
    for check_protein, check_next in relaxation_levels:
        for i, cand in enumerate(deck):
            if last_recipe is not None and cand.id == last_recipe.id:
                continue
            if check_next and avoid_recipe is not None and cand.id == avoid_recipe.id:
                continue
            if (check_protein and last_recipe is not None
                    and cand.protein_type == last_recipe.protein_type):
                continue
            return deck.pop(i)
    return deck.pop(0)


# DOC: meal_planner#schedule-changes
def _entry(day, recipe, plan_type, metadata):
    return MealPlan(date=day, recipe=recipe, recipe_name=recipe.name if recipe else '',
                    plan_type=plan_type, **metadata)


def generate_meal_plan(start_date, num_days, identity=None):
    """
    Fill a date range with generated meals.

    - Archives only *generated* plans from start_date onward. Manual overrides
      and skip days are preserved and treated as fixed points in the walk.
    - Deals from shuffled full-cycle decks (each recipe appears `frequency`
      times per cycle before anything repeats).
    - Never repeats yesterday's recipe, looking *through* skip days: if
      Saturday is a skip, Friday and Sunday count as consecutive meals.
    - Avoids dealing tomorrow's pinned recipe today (best-effort: yields if
      the deck's final cards force it), and prefers to vary protein.

    Returns the list of created MealPlan objects.
    """
    num_days = valid_range(start_date, num_days)
    metadata = addition_metadata(MealPlan.AddedVia.GENERATE, identity)
    with transaction.atomic():
        recipes = list(Recipe.objects.active())
        if not recipes:
            return []
        MealPlan.objects.filter(
            date__gte=start_date, plan_type='generated'
        ).archive(MealPlan.RemovedVia.REGENERATE, identity)

        pinned = {
            mp.date: mp
            for mp in MealPlan.objects.active().filter(
                date__range=(start_date, start_date + timedelta(days=num_days))
            ).select_related('recipe')
        }

        # Last actually-eaten meal before the range, skipping over skip days
        prev = (
            MealPlan.objects.active()
            .filter(date__lt=start_date, recipe__isnull=False)
            .order_by('-date')
            .first()
        )
        last_recipe = prev.recipe if prev else None

        deck = []
        to_create = []
        for offset in range(num_days):
            day = start_date + timedelta(days=offset)

            if day in pinned:
                if pinned[day].recipe is not None:
                    last_recipe = pinned[day].recipe
                # Skip days leave last_recipe untouched on purpose --
                # the repeat guard looks through them.
                continue

            tomorrow = pinned.get(day + timedelta(days=1))
            avoid = tomorrow.recipe if (tomorrow and tomorrow.recipe) else None

            if not deck:
                deck = _build_deck(recipes)

            chosen = _draw(deck, last_recipe=last_recipe, avoid_recipe=avoid)
            to_create.append(_entry(day, chosen, 'generated', metadata))
            last_recipe = chosen

        return MealPlan.objects.bulk_create(to_create)


def insert_skip_day(skip_date, identity=None):
    """
    Insert a skip day. Generated meals cascade forward to make room, hopping
    over any pinned dates; manual overrides and existing skip days stay put.
    Whatever sits on skip_date itself is displaced regardless of type (the
    user explicitly said "we're not cooking that day").

    Idempotent: inserting a skip on an existing skip day is a no-op.
    """
    valid_date(skip_date)
    with transaction.atomic():
        active = MealPlan.objects.active()
        existing = active.filter(date=skip_date).first()
        if existing is not None and existing.plan_type == 'skip':
            return
        future = active.filter(date__gte=skip_date)
        movable = future.filter(Q(plan_type='generated') | Q(date=skip_date))
        anchored_dates = set(future.exclude(plan_type='generated').exclude(date=skip_date)
                             .values_list('date', flat=True))
        replacements = []
        metadata = addition_metadata(MealPlan.AddedVia.SHIFT, identity)
        cursor = None
        for plan in movable.select_related('recipe').order_by('date'):
            target = plan.date + timedelta(days=1)
            if cursor is not None and target <= cursor:
                target = cursor + timedelta(days=1)
            while target in anchored_dates:
                target += timedelta(days=1)
            valid_date(target)
            shifted = _entry(target, plan.recipe, plan.plan_type, metadata)
            shifted.shifted_from_id = plan.pk
            replacements.append(shifted)
            cursor = target

        movable.archive(MealPlan.RemovedVia.SHIFT, identity)
        replacements.append(_entry(skip_date, None, 'skip', addition_metadata(MealPlan.AddedVia.SKIP, identity)))
        MealPlan.objects.bulk_create(replacements)


def set_manual_override(meal_date, recipe, identity=None):
    """Pin a specific recipe to a date. Survives regeneration."""
    valid_date(meal_date)
    with transaction.atomic():
        previous = MealPlan.objects.active().filter(date=meal_date)
        if previous.filter(plan_type='manual', recipe=recipe).exists():
            return
        previous.archive(MealPlan.RemovedVia.SWAP, identity)
        _entry(meal_date, recipe, 'manual', addition_metadata(MealPlan.AddedVia.SWAP, identity)).save()


# DOC: meal_planner#month-view
def exchange_meals(source, target, expected_id, identity):
    if source == target:
        raise InputError('Choose two different dates.')
    with transaction.atomic():
        plans = MealPlan.objects.active().filter(date__in=[source, target]).select_related('recipe')
        entries = {plan.date: plan for plan in plans}
        if len(entries) != 2 or any(not plan.recipe_id for plan in entries.values()):
            raise InputError('Both dates need a planned meal to swap.')
        if entries[source].pk != expected_id:
            raise InputError('The meal has changed. Reopen the calendar before swapping.')
        plans.archive(MealPlan.RemovedVia.EXCHANGE, identity)
        metadata = addition_metadata(MealPlan.AddedVia.EXCHANGE, identity)
        for old_date, new_date in ((source, target), (target, source)):
            old = entries[old_date]
            moved = _entry(new_date, old.recipe, old.plan_type, metadata)
            moved.shifted_from = old
            moved.save()
