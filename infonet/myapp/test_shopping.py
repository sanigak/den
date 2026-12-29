"""DOC: shopping_list"""
from datetime import date, datetime, timezone
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase, override_settings

from .grocery_ai import classify
from .grocery_rules import legacy_category, rule_category
from .models import Item, MealPlan, Recipe, SecurityState
from .shopping_pdf import _columns, _draw_column, _sections
from .test_comments import identity_map, person_headers


class AisleRulesTests(SimpleTestCase):
    def test_products_beyond_the_master_list(self):
        aisles = {
            'Produce': ('Kohlrabi', 'fresh turmeric', 'shiitake mushrooms', 'sugar snap peas'),
            'Bakery': ('Lavash', 'babka', 'cardamom crumpets', 'coffee cake'),
            'Meat & Seafood': ('Halibut fillets', 'venison tenderloin', 'calamari', 'turkey drumsticks'),
            'Dairy & Eggs': ('Burrata', 'crème fraîche', 'Manchego', 'clotted cream'),
            'Deli & Refrigerated': ('Tabbouleh', 'shaved ham', 'fresh gnocchi', 'smoky baba ganoush'),
            'Pantry': ('Pistachio butter', 'pumpkin waffle mix', 'mushroom gravy', 'buckwheat groats'),
            'Snacks & Candy': ('Dried mango', 'salted caramel pralines', 'turkey snack sticks', 'hazelnut biscotti'),
            'Beverages': ('Oolong tea', 'black cherry seltzer', 'unsweetened cold brew', 'soju'),
            'Frozen': ('Shrimp gyoza', 'raspberry ice lollies', 'vegetable pierogies', 'lemon granita'),
            'Household': ('Water filters', 'lemon dishwasher tablets', 'fabric softener', 'washable tea towels'),
            'Personal Care': ('Cocoa body butter', 'peppermint mouthwash', 'mineral sunscreen', 'contact lens solution'),
            'Baby & Pets': ('Salmon kitten treats', 'toddler training pants', 'millet bird food', 'infant formula'),
        }
        for aisle, names in aisles.items():
            for name in names:
                for entry in (name, f'2 packs of {name.upper()} (weekly shop)'):
                    with self.subTest(entry=entry):
                        self.assertEqual(rule_category(entry), aisle)

    def test_form_aisle_and_product_take_precedence_over_ingredients(self):
        examples = {
            'baby carrots': 'Produce', 'baby carrot puree baby food': 'Baby & Pets',
            'rosemary (fresh)': 'Produce', 'rosemary (dried)': 'Pantry',
            'organic apricots': 'Produce', 'freeze-dried apricots': 'Snacks & Candy',
            'almond butter cookies': 'Snacks & Candy', 'cookie dough ice cream': 'Frozen',
            'ice cream scoop': 'Household', 'ear plugs': 'Personal Care',
            'frozen dog biscuits': 'Baby & Pets', 'frozen food storage bags': 'Household',
            'canned artichokes': 'Pantry', 'cans of cranberry soda': 'Beverages',
            'hummus with roasted peppers': 'Deli & Refrigerated', 'olive oil for focaccia': 'Pantry',
            'spinach [for the cheese dip]': 'Produce', 'steak, sliced thinly': 'Meat & Seafood',
            '1 can of tuna in spring water': 'Pantry', 'thyme (2 sprigs) (pot roast)': 'Pantry',
            'black pepper grinder refill': 'Pantry', 'sliced turkey breast': 'Deli & Refrigerated',
            'puppy treats, bacon flavor': 'Baby & Pets', 'dish detergent lemon scented': 'Household',
            'seltzer peach flavor': 'Beverages', 'olive oil without garlic': 'Pantry',
            'vanilla ice cream cake': 'Frozen', 'rice cereal free from milk': 'Pantry',
        }
        for name, aisle in examples.items():
            with self.subTest(name=name):
                self.assertEqual(rule_category(name), aisle)

    def test_unlisted_misspellings_and_uncertain_inputs(self):
        examples = {
            'bratwrust': 'Meat & Seafood', 'focccacia': 'Bakery',
            'unscented mositurizer': 'Personal Care', 'tamarri': 'Pantry',
            'light blubs': 'Household', 'cucumber moothwash': 'Personal Care',
            'green herb gnocchi (fresh)': 'Deli & Refrigerated', 'shaved turkye': 'Deli & Refrigerated',
            'cofeee grinder': 'Household', 'whipped shea body buter': 'Personal Care',
            '2 rolls of mystery refills': None, '1 box of printer cartridges': None,
            '3 oz mystery fixture (lemon chicken)': None, 'shipping labels': None,
            'wallpaper samples': None, 'ska': None, '': None,
        }
        for name, aisle in examples.items():
            with self.subTest(name=name):
                self.assertEqual(rule_category(name), aisle)

    def test_historical_backfill_keeps_original_classifications(self):
        self.assertEqual(legacy_category('powdered milk (cake recipe)'), 'Dairy & Eggs')
        self.assertEqual(rule_category('powdered milk (cake recipe)'), 'Pantry')

    def test_compounds_quantities_and_word_boundaries(self):
        examples = {
            '2 lbs organic SWEET-POTATOES': 'Produce', 'jalapeños': 'Produce', 'cherry tomatoes': 'Produce',
            'Canned green beans': 'Pantry', 'chicken stock, 32 oz': 'Pantry', 'egg noodles': 'Pantry',
            'Frozen sweet potatoes': 'Frozen', 'ice cream sandwiches': 'Frozen', 'ground turkey': 'Meat & Seafood',
            '2% milk': 'Dairy & Eggs', 'vanilla oat milk': 'Dairy & Eggs', 'hot dog buns': 'Bakery',
            'chicken salad': 'Deli & Refrigerated', 'fish sauce': 'Pantry', 'coffee filters': 'Household',
            'sour cream': 'Dairy & Eggs', 'hand cream': 'Personal Care', 'coconut cream': 'Pantry',
            'beef jerky': 'Snacks & Candy', 'canned cat food': 'Baby & Pets', 'orange juice': 'Beverages',
            'eggplant': 'Produce', 'shamrock': None, 'hamster wheel': None, '1 can of diced tomatoes': 'Pantry',
            '6 cans of root beer': 'Beverages', 'dried basil': 'Pantry', 'fresh basil': 'Produce',
        }
        for item, aisle in examples.items():
            with self.subTest(item=item):
                self.assertEqual(rule_category(item), aisle)
        self.assertEqual(legacy_category('onions (Fish Tacos)'), 'Produce')
        self.assertEqual(legacy_category('unrecognized (Fish Tacos)'), 'Other')
        self.assertEqual(legacy_category('peas (frozen)'), 'Frozen')

    def test_provider_output_can_only_assign_known_labels_in_order(self):
        with patch('myapp.grocery_ai.subprocess.run') as run:
            run.return_value.stdout = '["Produce","<b>","Pantry",null]'
            self.assertEqual(classify(['a', 'b', 'c', 'd'], 'test'), ['Produce', 'Other', 'Pantry', 'Other'])
            for invalid in ('{}', '["Produce"]', 'not JSON'):
                run.return_value.stdout = invalid
                with self.assertRaises(ValueError):
                    classify(['a', 'b'], 'test')


class ShoppingListTests(TestCase):
    def assert_pdf_export(self, path, expected, **options):
        with patch('myapp.shopping_pdf._draw_column', wraps=_draw_column) as draw:
            response = self.client.post(path, **options)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertEqual(response['Cache-Control'], 'no-store')
        self.assertTrue(response.content.startswith(b'%PDF-'))
        self.assertTrue(response.content.rstrip().endswith(b'%%EOF'))
        sections = [(aisle, [row.getPlainText() for row in rows])
                    for call in draw.call_args_list for aisle, rows in call.args[2]]
        self.assertEqual(sections, expected)
        return response

    @override_settings(DEN_AI_ENABLED=True, OPENROUTER_API_KEY='test-only')
    def test_new_rules_save_locally_and_uncertain_spellings_reach_fallback(self):
        with patch('myapp.grocery_ai.classify', return_value=['Pantry']) as provider:
            for content, expected in [('mositurizer (weekly shop)', 'Personal Care'),
                                      ('dried wild blueberries', 'Snacks & Candy')]:
                self.assertEqual(self.client.post('/shopping/', {'content': content}).status_code, 302)
                self.assertEqual(Item.objects.get(content=content).category, expected)
            provider.assert_not_called()
            self.assertEqual(self.client.post('/shopping/', {'content': 'stck'}).status_code, 302)
            provider.assert_called_once_with(['stck'], 'test-only')
            self.assertEqual(Item.objects.get(content='stck').category, 'Pantry')

    @override_settings(DEN_AI_ENABLED=True, OPENROUTER_API_KEY='test-only')
    def test_planner_uses_bare_ingredient_once_across_recipes(self):
        for day, title in [(1, 'Rice bowl'), (2, 'Chicken tacos')]:
            recipe = Recipe.objects.create(name=title, ingredients=['lemons', 'unknown fixture'])
            MealPlan.objects.create(date=date(2026, 8, day), recipe=recipe)
        with patch('myapp.grocery_ai.classify', return_value=['Pantry']) as provider:
            for _ in range(2):
                response = self.client.post('/planner/add-to-shopping/',
                                            {'start_date': '2026-08-01', 'end_date': '2026-08-02'})
                self.assertEqual(response.status_code, 302)
            provider.assert_called_once_with(['unknown fixture'], 'test-only')
        self.assertEqual(Item.objects.filter(content__startswith='lemons', category='Produce').count(), 2)
        self.assertEqual(Item.objects.filter(content__startswith='unknown', category='Pantry').count(), 2)

    @override_settings(DEN_DISPLAY_TIME_ZONE='America/New_York')
    def test_table_controls_local_time_and_action_order(self):
        row = Item.objects.create(content='synthetic item', category='Bakery')
        Item.objects.filter(pk=row.pk).update(created_at=datetime(2026, 2, 3, 1, 15, tzinfo=timezone.utc))
        page = self.client.get('/shopping/')
        self.assertContains(page, 'Feb 2, 2026, 8:15 PM EST')
        self.assertContains(page, 'class="column-sort"', count=3)
        self.assertContains(page, 'class="column-filter"', count=3)
        html = page.content.decode()
        positions = [html.index(label) for label in (
            'Clear List</button>', 'Smart Export</button>', 'Smart Export &amp; Clear</button>',
            'data-column-table="items"',
        )]
        self.assertEqual(positions, sorted(positions))
        self.assertContains(page, 'class="btn btn-smart"', count=2)
        self.assertNotContains(page, 'organized by aisle')

    def test_add_and_remove_preserve_distinct_server_verified_actors(self):
        with tempfile.TemporaryDirectory() as directory:
            registry = Path(directory) / 'devices.json'
            registry.write_text(json.dumps(identity_map()))
            with self.settings(DEN_DEVICE_MAP_FILE=str(registry)):
                response = self.client.post('/shopping/', {
                    'content': 'Lemons', 'added_by': 'Wrong', 'added_via': 'planner',
                }, secure=True, **person_headers())
                self.assertEqual(response.status_code, 302)
                item = Item.objects.get()
                url = f'/shopping/delete/{item.pk}/'
                response = self.client.post(url, {'removed_by': 'Wrong', 'removed_via': 'clear'},
                                            secure=True, **person_headers('sam'))
                self.assertEqual(response.status_code, 302)
                self.assertEqual(self.client.post(url, secure=True, **person_headers()).status_code, 404)
        item.refresh_from_db()
        self.assertEqual((item.added_via, item.added_by, item.added_device_id), ('manual', 'Alex', 'alex-node'))
        self.assertEqual((item.removed_via, item.removed_by, item.removed_device_id), ('remove', 'Sam', 'sam-node'))
        self.assertGreaterEqual(item.removed_at, item.created_at)
        self.assertContains(self.client.get('/shopping/'), 'Your shopping list is empty.')

    def test_bulk_clear_archives_only_active_items_and_planner_can_add_them_again(self):
        recipe = Recipe.objects.create(name='Test stew', ingredients=['onions', 'beans'])
        MealPlan.objects.create(date=date(2026, 1, 2), recipe=recipe)
        transfer = {'start_date': '2026-01-02', 'end_date': '2026-01-02'}
        with tempfile.TemporaryDirectory() as directory:
            registry = Path(directory) / 'devices.json'
            registry.write_text(json.dumps(identity_map()))
            with self.settings(DEN_DEVICE_MAP_FILE=str(registry)):
                self.client.post('/planner/add-to-shopping/', transfer, secure=True, **person_headers())
                self.client.post('/shopping/clear/', secure=True, **person_headers('sam'))
        archived = list(Item.objects.order_by('pk'))
        self.assertEqual(len(archived), 2)
        self.assertEqual(archived[0].removed_at, archived[1].removed_at)
        for item in archived:
            self.assertEqual((item.added_via, item.added_by, item.added_device_id), ('planner', 'Alex', 'alex-node'))
            self.assertEqual((item.removed_via, item.removed_by, item.removed_device_id), ('clear', 'Sam', 'sam-node'))
        for _ in range(2):
            self.assertEqual(self.client.post('/planner/add-to-shopping/', transfer).status_code, 302)
        self.assertEqual(Item.objects.active().count(), 2)
        self.assertEqual(Item.objects.count(), 4)
        self.assertEqual(self.client.post('/shopping/download-and-clear/').status_code, 200)
        self.assertFalse(Item.objects.active().exists())
        self.assertEqual(Item.objects.filter(removed_via='export_clear', added_by='', removed_by='').count(), 2)
        for item in archived:
            original_time = item.removed_at
            item.refresh_from_db()
            self.assertEqual(item.removed_at, original_time)
            self.assertEqual(item.removed_via, 'clear')

    def test_unknown_device_cannot_supply_identity(self):
        forged = {'added_by': 'Alex', 'added_device_id': 'alex-node',
                  'removed_by': 'Sam', 'removed_device_id': 'sam-node'}
        self.client.post('/shopping/', {'content': 'Bananas', **forged}, **person_headers())
        self.client.post('/shopping/clear/', forged, **person_headers('sam'))
        item = Item.objects.get()
        self.assertEqual((item.added_by, item.added_device_id, item.removed_by, item.removed_device_id),
                         ('', '', '', ''))
        self.assertEqual((item.added_via, item.removed_via), ('manual', 'clear'))

    def test_exports_match_active_snapshot_and_stamp_the_exporting_device(self):
        self.client.post('/shopping/', {'content': 'retired fixture'})
        self.client.post('/shopping/clear/')
        for name in ('Rice', 'Bananas', 'Café unknown', 'Bananas'):
            self.client.post('/shopping/', {'content': name})
        plain = self.client.get('/shopping/download/')
        self.assertEqual(plain.content, 'Bananas\nBananas\nRice\nCafé unknown'.encode())
        self.assertTrue(plain['Content-Disposition'].endswith('.txt"'))
        expected = [('Produce', ['Bananas', 'Bananas']), ('Pantry', ['Rice']), ('Other', ['Café unknown'])]
        response = self.assert_pdf_export('/shopping/smart-export/', expected)
        self.assertEqual(Item.objects.active().count(), 4)
        with tempfile.TemporaryDirectory() as directory:
            registry = Path(directory) / 'devices.json'
            registry.write_text(json.dumps(identity_map()))
            with self.settings(DEN_DEVICE_MAP_FILE=str(registry)):
                download = self.assert_pdf_export('/shopping/download-and-clear/', expected,
                                                  secure=True, **person_headers())
        self.assertEqual(download['Content-Disposition'], response['Content-Disposition'])
        self.assertEqual(Item.objects.filter(removed_via='export_clear', removed_by='Alex',
                                            removed_device_id='alex-node').count(), 4)
        self.assertFalse(Item.objects.active().exists())
        self.assertEqual(self.client.post('/shopping/smart-export/').status_code, 400)
        self.assertEqual(self.client.post('/shopping/download-and-clear/').status_code, 400)
        self.assertEqual(self.client.get('/shopping/download/').content, b'')

    @override_settings(DEN_DISPLAY_TIME_ZONE='America/New_York')
    def test_pdf_respects_corrections_recipe_names_and_household_date(self):
        self.client.post('/shopping/', {'content': 'Peas'})
        peas = Item.objects.get()
        self.assertEqual(peas.category, 'Produce')
        self.client.post(f'/shopping/{peas.pk}/category/', {'category': 'Frozen'})
        recipe = Recipe.objects.create(name='Rice & beans', ingredients=['limes', 'sour cream'])
        MealPlan.objects.create(date=date(2026, 2, 1), recipe=recipe)
        self.client.post('/planner/add-to-shopping/', {'start_date': '2026-02-01', 'end_date': '2026-02-01'})
        Item.objects.create(content='1⅓ cups <b>oats</b>', category='Pantry')
        expected = [('Produce', ['limes (Rice & beans)']), ('Dairy & Eggs', ['sour cream (Rice & beans)']),
                    ('Pantry', ['1 1/3 cups <b>oats</b>']), ('Frozen', ['Peas'])]
        with patch('myapp.views.timezone.now', return_value=datetime(2026, 2, 3, 1, 15, tzinfo=timezone.utc)):
            response = self.assert_pdf_export('/shopping/smart-export/', expected)
        self.assertEqual(response['Content-Disposition'], 'attachment; filename="shopping_list_2026-02-02.pdf"')

    def test_pdf_repeats_headings_without_losing_or_splitting_long_items(self):
        names = [f'{i:03}' + 'W' * 497 for i in range(9)]
        columns = _columns(_sections([Item(content=name, category='Household') for name in names]))
        self.assertGreater(len(columns), 2)
        self.assertTrue(all(len(column) == 1 and column[0][0] == 'Household' for column in columns))
        self.assertEqual([row.getPlainText() for column in columns for row in column[0][1]], names)

    def test_export_generation_failure_preserves_active_rows(self):
        item = Item.objects.create(content='Bread')
        with patch('myapp.views.shopping_pdf', side_effect=RuntimeError('Synthetic failure')):
            with self.assertRaises(RuntimeError):
                self.client.post('/shopping/download-and-clear/')
        self.assertIsNone(Item.objects.get(pk=item.pk).removed_at)

    @override_settings(DEN_AI_ENABLED=True, OPENROUTER_API_KEY='test-only')
    def test_late_classification_leaves_archived_category_intact(self):
        def clear_during_classification(*args):
            self.client.post('/shopping/clear/')
            return ['Pantry']

        with patch('myapp.grocery_ai.classify', side_effect=clear_during_classification):
            self.client.post('/shopping/', {'content': 'unknown fixture'})
        item = Item.objects.get()
        self.assertEqual((item.category, item.removed_via), ('Other', 'clear'))

    @override_settings(DEN_AI_ENABLED=True, OPENROUTER_API_KEY='test-only')
    def test_active_ai_lease_cannot_block_add_or_export(self):
        SecurityState.objects.update(ai_until=9999999999, ai_owner='previous')
        with patch('myapp.grocery_ai.classify') as provider:
            self.assertEqual(self.client.post('/shopping/', {'content': 'mystery fixture'}).status_code, 302)
            self.assertEqual(Item.objects.get().category, 'Other')
            self.assertEqual(self.client.post('/shopping/smart-export/').status_code, 200)
            provider.assert_not_called()
        self.assertEqual(SecurityState.objects.get().ai_owner, 'previous')
