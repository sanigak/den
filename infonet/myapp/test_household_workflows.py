from datetime import date, timedelta
from io import StringIO
import json
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase, override_settings

from .device_identity import CommentIdentity
from .models import CategoryChange, HouseholdProject, Item, MealPlan, Recipe
from .scheduler import generate_meal_plan


class CalendarWindowTests(TestCase):
    def test_short_and_six_week_months_and_neighbor_assignments(self):
        recipe = Recipe.objects.create(name='Chili', protein_type='beef')
        MealPlan.objects.create(date=date(2026, 3, 1), recipe=recipe)
        feb = self.client.get('/planner/', {'year': 2026, 'month': 2})
        self.assertContains(feb, 'class="day-open"', count=35)
        self.assertEqual(feb.context['weeks'][-1][0]['meal_plan'].recipe, recipe)
        self.assertTrue(feb.context['weeks'][-1][0]['outside'])
        for month, year in [(5, 2027), (1, 1900), (12, 2100)]:
            windows = []
            for window in ('first', 'last'):
                page = self.client.get('/planner/', {'year': year, 'month': month, 'weeks': window})
                days = [day for week in page.context['weeks'] for day in week]
                self.assertEqual(len(days), 35)
                self.assertEqual(days[-1]['date'] - days[0]['date'], timedelta(days=34))
                self.assertEqual(days[0]['date'].weekday(), 6)
                for day in days:
                    if not 1900 <= day['date'].year <= 2100:
                        self.assertFalse(day['editable'])
                windows.extend(day['day'] for day in days if not day['outside'])
            self.assertEqual(set(windows), set(range(1, 32)))

    def test_exchange_preserves_types_and_retries_cannot_reverse_it(self):
        first = Recipe.objects.create(name='First', protein_type='pork')
        second = Recipe.objects.create(name='Second', protein_type='fish')
        old = MealPlan.objects.create(date='2099-04-01', recipe=first, plan_type='generated')
        MealPlan.objects.create(date='2099-04-02', recipe=second, plan_type='manual')
        data = dict(date='2099-04-01', target_date='2099-04-02', entry_id=old.pk)
        self.assertEqual(self.client.post('/planner/swap/', data).status_code, 302)
        self.assertEqual(self.client.post('/planner/swap/', data).status_code, 400)
        self.assertEqual(list(MealPlan.objects.active().values_list('recipe_id', 'plan_type')),
                         [(second.pk, 'manual'), (first.pk, 'generated')])
        self.assertEqual(MealPlan.objects.active().get(date='2099-04-02').shifted_from_id, old.pk)
        self.assertEqual(MealPlan.objects.filter(removed_via='exchange').count(), 2)


class HouseholdWorkflowTests(TestCase):
    @patch('myapp.forms.household_members', return_value=['Alex', 'Sam'])
    @patch('myapp.views._household_today', return_value=date(2026, 4, 8))
    def test_assignment_and_overdue_rules(self, _today, _members):
        data = dict(name='Paint', project_type='other', urgency=2,
                    assignees=['Sam', 'Alex', 'Sam'], due_date='2026-04-07')
        self.assertEqual(self.client.post('/projects/', data).status_code, 302)
        project = HouseholdProject.objects.get()
        self.assertEqual(project.assignees, ['Alex', 'Sam'])
        def overdue():
            return self.client.get('/projects/?status=all').context['projects'][0].overdue
        self.assertTrue(overdue())
        url = f'/projects/{project.pk}/edit/'
        draft = self.client.post(url, {**data, 'assignees': ['Unknown']})
        self.assertIn('assignees', draft.context['form'].errors)
        self.client.post(f'/projects/{project.pk}/completion/', {'is_completed': 'true'})
        self.assertFalse(overdue())
        self.client.post(f'/projects/{project.pk}/completion/', {'is_completed': 'false'})
        self.client.post(url, {**data, 'due_date': '2026-04-08', 'assignees': []})
        self.assertFalse(overdue())
        project.refresh_from_db()
        self.assertEqual(project.assignees, [])
        self.client.post(url, {**data, 'due_date': ''})
        self.assertFalse(overdue())

    def test_recipe_history_excludes_archived_recipes_from_every_writer(self):
        data = dict(name='Test soup', protein_type='fish', frequency='2', ingredients_text='Fish\nRice')
        alex = CommentIdentity('Alex', 'node-a')
        sam = CommentIdentity('Sam', 'node-s')
        with patch('myapp.views.comment_identity', return_value=alex):
            self.client.post('/recipes/add/', {**data, 'added_by': 'forged'})
        recipe = Recipe.objects.get()
        generate_meal_plan(date(2099, 4, 1), 2)
        url = f'/recipes/{recipe.pk}/'
        with patch('myapp.views.comment_identity', return_value=sam):
            self.client.post(url + 'edit/', {**data, 'name': 'Fish stew'})
            self.client.post(url + 'delete/', {'removed_by': 'forged'})
        recipe.refresh_from_db()
        self.assertEqual((recipe.added_by, recipe.added_device_id, recipe.added_via), ('Alex', 'node-a', 'manual'))
        self.assertEqual((recipe.edited_by, recipe.edited_device_id), ('Sam', 'node-s'))
        self.assertEqual((recipe.removed_by, recipe.removed_device_id, recipe.removed_via), ('Sam', 'node-s', 'delete'))
        self.assertLessEqual(recipe.created_at, recipe.edited_at)
        self.assertLessEqual(recipe.edited_at, recipe.removed_at)
        self.assertEqual(recipe.ingredients, ['Fish', 'Rice'])
        self.assertEqual(MealPlan.objects.filter(recipe=recipe, recipe_name='Test soup', removed_via='recipe_delete').count(), 2)
        self.assertFalse(MealPlan.objects.active().exists())
        self.assertEqual(generate_meal_plan(date(2099, 4, 1), 2), [])
        self.assertNotContains(self.client.get('/recipes/'), 'Fish stew')
        self.assertNotContains(self.client.get('/planner/'), 'Fish stew')
        self.assertEqual(self.client.post(url + 'edit/', data).status_code, 404)
        self.assertEqual(self.client.post(url + 'delete/').status_code, 404)
        self.assertEqual(self.client.post('/planner/swap/', {'date': '2099-04-01', 'recipe_id': recipe.pk}).status_code, 404)

    @override_settings(DEN_AI_ENABLED=True, OPENROUTER_API_KEY='test-only')
    def test_rule_misses_and_corrections_remain_reviewable_after_clear(self):
        self.client.post('/shopping/', {'content': 'Rice'})
        rice = Item.objects.get()
        self.assertEqual((rice.classification, rice.automatic_category), ('rule', 'Pantry'))
        def correct_while_waiting(*args):
            item = Item.objects.get(category_input='unknown fixture')
            self.client.post(f'/shopping/{item.pk}/category/', {'category': 'Bakery', 'changed_by': 'forged'})
            return ['Beverages']
        with patch('myapp.grocery_ai.classify', side_effect=correct_while_waiting):
            self.client.post('/shopping/', {'content': 'unknown fixture'})
        item = Item.objects.get(category_input='unknown fixture')
        self.assertEqual((item.classification, item.automatic_category, item.category), ('llm', 'Beverages', 'Bakery'))
        url = f'/shopping/{item.pk}/category/'
        with patch('myapp.views.comment_identity', return_value=CommentIdentity('Alex', 'node-a')):
            self.client.post(url, {'category': 'Frozen'})
            self.client.post(url, {'category': 'Frozen'})
        self.assertEqual(self.client.post(url, {'category': 'Invalid'}).status_code, 400)
        self.assertEqual(list(CategoryChange.objects.order_by('pk').values_list('old_category', 'new_category',
                         'changed_by', 'device_id')), [('Other', 'Bakery', '', ''), ('Bakery', 'Frozen', 'Alex', 'node-a')])
        self.client.post('/shopping/clear/')
        self.assertEqual(self.client.post(url, {'category': 'Other'}).status_code, 404)
        output = StringIO()
        call_command('grocery_rule_review', stdout=output)
        report = json.loads(output.getvalue())
        self.assertEqual((report['input'], report['saved_category'], report['archived']), ('unknown fixture', 'Frozen', True))
        self.assertEqual(report['corrections'][-1]['after'], 'Frozen')
