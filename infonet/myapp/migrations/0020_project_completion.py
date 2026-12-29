"""DOC: household_projects#completion-records"""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('myapp', '0019_homerule_options')]
    operations = [
        migrations.AddField(model_name='householdproject', name='completed_at',
                            field=models.DateTimeField(null=True, editable=False)),
        migrations.AddField(model_name='householdproject', name='completed_by',
                            field=models.CharField(max_length=64, blank=True, editable=False)),
    ]
