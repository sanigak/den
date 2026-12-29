"""DOC: workouts#sharing-gym-wins"""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('myapp', '0020_project_completion')]
    operations = [
        migrations.CreateModel(
            name='WorkoutTVShare',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('athlete', models.CharField(max_length=64, unique=True)),
            ],
        ),
    ]
