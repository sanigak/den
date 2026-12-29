"""DOC: shopping_list#existing-items"""
from django.db import migrations, models

from myapp.grocery_rules_v1 import legacy_category


def categorize_existing(apps, schema_editor):
    items = apps.get_model('myapp', 'Item').objects.using(schema_editor.connection.alias)
    rows = list(items.all())
    for row in rows:
        row.category = legacy_category(row.content)
    items.bulk_update(rows, ['category'], batch_size=100)


class Migration(migrations.Migration):
    dependencies = [('myapp', '0010_configurable_comment_authors')]
    operations = [
        migrations.AddField(model_name='item', name='category',
                            field=models.CharField(default='Other', max_length=32)),
        migrations.RunPython(categorize_existing, migrations.RunPython.noop),
    ]
