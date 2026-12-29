"""DOC: home_control#preview"""
import argparse
from datetime import time, timedelta
import json
import os
from pathlib import Path
import sys
import tempfile
from threading import Event, Thread


def examples(folder):
    from django.conf import settings
    from django.utils import timezone
    from myapp import home_engine as engine
    from myapp.models import HomeListener, HomeRule, Item, MealPlan, Recipe

    if not engine.demo() or settings.DATA_DIR != folder.resolve() or engine.controller():
        raise RuntimeError('Home preview requires isolated development settings.')
    now = timezone.now()
    desk = HomeListener.objects.create(node='sample-pc', name='Office PC', scopes=['activity', 'power', 'door_candidate'])
    desk.sample, desk.seen = {'activity': 'idle', 'power': 'ac'}, now
    desk.save()
    HomeListener.objects.create(node='demo', name='Practice phone', scopes=['presence'])
    HomeRule.objects.create(name='Back from work', trigger='arrival', source='phone', door='door',
                            start=time(16), end=time(20), days=list('01234'), scene='welcome', binding='demo')
    engine.record('Demo', 'Back from work · Phone and door opened within two minutes', 'would run')
    Item.objects.create(content='Spaghetti', category='Other', removed_at=now, removed_via='clear')
    recipe = Recipe.objects.create(name='Lemon pasta', ingredients=['Lemon', 'Spaghetti'], protein_type='veggie',
                                   removed_at=now, removed_via='delete')
    MealPlan.objects.create(date=engine.local(now).date() - timedelta(days=2), recipe=recipe,
                            recipe_name=recipe.name, removed_at=now, removed_via='range')
    cards = []
    for key, title, detail, age in [
        ('movie', 'Movies under the stars', 'Bring a blanket for a comedy in the park.', 0),
        ('garden', 'Plant swap', 'Trade a cutting at the community garden.', 3),
    ]:
        start = now - timedelta(days=age, hours=2)
        cards.append(dict(id=key, title=title, detail=detail, desk='event', area='Sample neighborhood',
                          notice='Practice bulletin', source='Den TV demo', checked_at=start.isoformat(),
                          starts_at=start.isoformat(), expires_at=(start + timedelta(days=1)).isoformat()))
    path = folder/'bulletins.json'
    path.write_text(json.dumps(cards), encoding='utf-8')
    settings.DEN_TV_LIBRARY_FILE = str(path)


def main():
    parser = argparse.ArgumentParser(description='Start a local Den preview with disposable examples.')
    parser.add_argument('--port', type=int, default=18376)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error('Choose a port from 1024 to 65535.')
    for key in list(os.environ):
        if key.upper().startswith(('DEN_', 'OPENROUTER_', 'DJANGO_')):
            del os.environ[key]
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'infonet'))
    with tempfile.TemporaryDirectory(prefix='den-home-demo-') as folder:
        os.environ.update(DEN_ENV='development', DEN_DATA_DIR=folder, DJANGO_SETTINGS_MODULE='infonet.settings')
        import django
        django.setup()
        from django.core.management import call_command
        from django.db import connections
        from myapp.home_worker import run
        call_command('migrate', interactive=False, verbosity=0)
        examples(Path(folder))
        stop = Event()
        worker = Thread(target=run, args=(stop,), daemon=True)
        worker.start()
        try:
            print(f'Practice only · http://127.0.0.1:{args.port}/control/', flush=True)
            call_command('runserver', f'127.0.0.1:{args.port}', use_reloader=False, insecure_serving=True)
        finally:
            stop.set()
            worker.join(timeout=10)
            connections.close_all()


if __name__ == '__main__':
    main()
