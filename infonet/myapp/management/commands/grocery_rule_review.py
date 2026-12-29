"""DOC: shopping_list#category-corrections"""
import json

from django.core.management.base import BaseCommand
from django.db.models import Exists, OuterRef, Q

from myapp.grocery_rules import rule_category
from myapp.models import CategoryChange, Item


class Command(BaseCommand):
    help = 'Report rule misses and household corrections as private JSON Lines.'

    def handle(self, *args, **options):
        changes = CategoryChange.objects.filter(item_id=OuterRef('pk'))
        items = Item.objects.filter(~Q(classification__in=['', Item.Classification.RULE]) | Exists(changes))
        for item in items.prefetch_related('category_changes').order_by('pk').iterator(chunk_size=250):
            history = sorted(item.category_changes.all(), key=lambda change: change.pk)
            ingredient = item.category_input or item.content
            row = dict(item_id=item.pk, input=ingredient, classification=item.classification or 'unknown',
                       automatic_category=item.automatic_category, saved_category=item.category,
                       current_rule=rule_category(ingredient), archived=item.removed_at is not None,
                       corrections=[dict(before=change.old_category, after=change.new_category,
                                         at=change.changed_at.isoformat()) for change in history])
            self.stdout.write(json.dumps(row, ensure_ascii=False))
