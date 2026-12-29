"""DOC: deployment#recovery"""
import argparse
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
from runpy import run_path
import sqlite3

OPTIONAL_TABLES = ('myapp_projectcomment', 'myapp_categorychange', 'myapp_workout', 'myapp_workouttvshare',
                   'myapp_homestate', 'myapp_homelight', 'myapp_homescene', 'myapp_homerule',
                   'myapp_homelistener', 'myapp_homeevent', 'myapp_homehuelight', 'myapp_homedevice')
TABLES = ('myapp_item', 'myapp_recipe', 'myapp_mealplan', 'myapp_householdproject', *OPTIONAL_TABLES)

# DOC: meal_planner#recipe-history
ENTRY_DEFAULTS = dict(added_by='', added_device_id='', added_via='', removed_at=None,
                      removed_by='', removed_device_id='', removed_via='')
LEGACY_DEFAULTS = {
    'myapp_homerule': dict(options='{}'),
    'myapp_homelistener': dict(history=0),
    'myapp_item': dict(**ENTRY_DEFAULTS, automatic_category='', category_input='', classification='', classified_at=None),
    'myapp_recipe': dict(**ENTRY_DEFAULTS, created_at=None, edited_at=None, edited_by='', edited_device_id=''),
    'myapp_householdproject': dict(assignees='[]', due_date=None, completed_at=None, completed_by=''),
    'myapp_mealplan': dict(**ENTRY_DEFAULTS, created_at=None, shifted_from_id=None),
}


def fingerprint(path):
    result = {}
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True)) as connection:
        for table in TABLES:
            exists = connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
            if not exists and table not in OPTIONAL_TABLES:
                raise ValueError('Required household table missing.')
            rows = []
            if exists:
                order = 'key' if table == 'myapp_homehuelight' else 'id'
                cursor = connection.execute(f'SELECT * FROM {table} ORDER BY {order}')
                fields = [column[0] for column in cursor.description]
                rows = [dict(LEGACY_DEFAULTS.get(table, {}), **dict(zip(fields, row))) for row in cursor]
                if table == 'myapp_item' and 'category' not in fields:
                    rules = Path(__file__).with_name('grocery_rules_v1.py')
                    if not rules.is_file():
                        rules = Path(__file__).resolve().parents[1]/'infonet/myapp/grocery_rules_v1.py'
                    legacy_category = run_path(str(rules))['legacy_category']
                    for row in rows:
                        row['category'] = legacy_category(row['content'])
                if table == 'myapp_mealplan' and 'recipe_name' not in fields:
                    names = dict(connection.execute('SELECT id, name FROM myapp_recipe'))
                    for row in rows:
                        row['recipe_name'] = names.get(row['recipe_id'], '')
            payload = json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()
            result[table] = {'count': len(rows), 'sha256': hashlib.sha256(payload).hexdigest()}
    return result


def copy_database(source, destination):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if source == destination:
        raise ValueError('Source and destination must differ.')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(source.as_uri()+'?mode=ro', uri=True)) as src:
        with closing(sqlite3.connect(destination)) as dst:
            src.backup(dst, pages=256, sleep=0.05)
            if dst.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise ValueError('Backup integrity check failed.')
    return fingerprint(destination)


def backup(root):
    root = Path(root).resolve()
    directory = root / 'backups'
    now = datetime.now(timezone.utc)
    target = directory / ('den-'+now.strftime('%Y%m%dT%H%M%S%fZ')+'.sqlite3')
    evidence = copy_database(root/'data/db.sqlite3', target)
    target.with_suffix('.json').write_text(json.dumps(evidence, indent=2)+'\n')
    cutoff = now - timedelta(days=30)
    for old in directory.glob('den-*.sqlite3'):
        if old.is_symlink():
            continue
        if datetime.fromtimestamp(old.stat().st_mtime, timezone.utc) < cutoff:
            old.unlink()
            old.with_suffix('.json').unlink(missing_ok=True)
    print(json.dumps({'backup': str(target), 'fingerprints': evidence}))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=('backup','copy','fingerprint'))
    parser.add_argument('--root', default=r'C:\ProgramData\DenHub')
    parser.add_argument('--source')
    parser.add_argument('--destination')
    args = parser.parse_args()
    if args.action == 'backup':
        backup(args.root)
    elif args.action == 'copy':
        print(json.dumps(copy_database(args.source, args.destination)))
    else:
        print(json.dumps(fingerprint(args.source)))


if __name__ == '__main__':
    main()
