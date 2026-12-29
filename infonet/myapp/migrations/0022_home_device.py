import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('myapp', '0021_workout_tv_share'),
    ]

    operations = [
        migrations.CreateModel(
            name='HomeDevice',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('code', models.SlugField(max_length=48, unique=True)),
                ('name', models.CharField(max_length=64)),
                ('kind', models.CharField(max_length=16)),
                ('channel', models.CharField(blank=True, max_length=8)),
                ('light', models.CharField(blank=True, max_length=32)),
                ('binding', models.CharField(blank=True, max_length=64)),
                ('specs', models.CharField(blank=True, max_length=240)),
                ('room', models.CharField(blank=True, max_length=40)),
                ('position', models.CharField(blank=True, max_length=200)),
                ('direction', models.CharField(blank=True, max_length=120)),
                ('notes', models.CharField(blank=True, max_length=320)),
                ('x_cm', models.IntegerField(blank=True, null=True)),
                ('y_cm', models.IntegerField(blank=True, null=True)),
                ('z_cm', models.IntegerField(blank=True, null=True)),
                ('yaw', models.IntegerField(blank=True, null=True)),
                ('pitch', models.IntegerField(blank=True, null=True)),
                ('status', models.CharField(max_length=12)),
                ('as_of', models.DateField(blank=True, null=True)),
                ('modified', models.DateTimeField(auto_now=True)),
                ('listener', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to='myapp.homelistener')),
            ],
            options={
                'constraints': [models.UniqueConstraint(condition=models.Q(('kind', 'speaker')), fields=('listener', 'channel'), name='home_speaker_channel')],
            },
        ),
    ]
