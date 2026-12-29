from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('myapp', '0017_home_control')]

    operations = [
        migrations.CreateModel(
            name='HomeHueLight',
            fields=[
                ('key', models.CharField(max_length=32, primary_key=True, serialize=False)),
                ('identifier', models.CharField(max_length=36)),
                ('binding', models.CharField(max_length=64)),
            ],
            options={
                'constraints': [
                    models.UniqueConstraint(fields=('binding', 'identifier'), name='home_hue_resource'),
                ],
            },
        ),
    ]
