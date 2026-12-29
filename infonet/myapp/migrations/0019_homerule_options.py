"""DOC: home_conditions#builder"""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('myapp', '0018_home_hue_light')]
    operations = [
        migrations.AddField(model_name='homerule', name='options', field=models.JSONField(default=dict)),
        migrations.AddField(model_name='homelistener', name='history', field=models.BooleanField(default=False)),
    ]
