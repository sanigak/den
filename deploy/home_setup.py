"""DOC: deployment#first-home-administrator"""
import argparse
from contextlib import closing
from datetime import datetime, timezone
from http.client import HTTPSConnection, HTTPException
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import time


ROOT = Path(r'C:\ProgramData\DenHub')
TAILSCALE = r'C:\Program Files\Tailscale\tailscale.exe'
CONTROLLERS = ('home_assistant', 'home_bluetooth', 'hue_bridge')


def require(condition):
    if not condition:
        raise ValueError


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs))
    return result


def document(path, limit=65536):
    require(path.resolve(strict=True) == path and path.is_file())
    with path.open('rb') as source:
        data = source.read(limit + 1)
    require(len(data) <= limit)
    value = json.loads(data.decode('utf-8-sig'), object_pairs_hook=unique)
    require(isinstance(value, dict))
    return value


def get_page(host, path):
    with closing(HTTPSConnection(host, timeout=5)) as client:
        client.request('GET', path)
        with client.getresponse() as response:
            require(response.status == 200 and response.headers.get_content_type() == 'text/html')
            body = response.read(1048577)
            require(len(body) <= 1048576)
            return body.decode('utf-8')


def identity(origin, status, registry, now):
    local = status['Self']
    host = local['DNSName'].removesuffix('.')
    require(status['BackendState'] == 'Running' and local['InNetworkMap'] and not local.get('Tags'))
    require(re.fullmatch(r'[a-z0-9-]+\.[a-z0-9-]+\.ts\.net', host) and origin == 'https://' + host)
    node = local['ID']
    require(re.fullmatch(r'[A-Za-z0-9_-]{1,64}', node))
    require(registry['version'] == 1 and -30 <= now - registry['generated_at'] <= 300)
    entry, = [item for item in registry['devices'] if item['id'] == node]
    require(entry['login'] == status['User'][str(local['UserID'])]['LoginName'].strip().lower())
    require(entry['addresses'] and set(entry['addresses']) == set(local['TailscaleIPs']))
    dashboard = get_page(host, '/control/')
    shown, = re.findall(r'<details class="hc-device">[^<]*<summary>[^<]*</summary>\s*'
                        r'<p>[^<]*</p>\s*<code>([A-Za-z0-9_-]+)</code>', dashboard)
    require(shown == node and '<h1>Home Control</h1>' in dashboard)
    return host, node


def identify():
    runtime = document(ROOT / 'den-runtime.json')
    release = Path(runtime['release'])
    require(runtime['mode'] == 'production' and not runtime.get('stagingCopy'))
    require(Path(runtime['root']) == ROOT and release.resolve(strict=True).parent == ROOT / 'releases')
    require(Path(sys.executable) == Path(runtime['python']) == release / 'venv/Scripts/python.exe')
    result = subprocess.run([TAILSCALE, 'status', '--json'], capture_output=True, check=True, timeout=15)
    require(len(result.stdout) <= 1048576)
    return identity(runtime['productionOrigin'], json.loads(result.stdout, object_pairs_hook=unique),
                    document(ROOT / 'identity/devices.json'), time.time())


def configure(existing, node, selection):
    require(existing.get('home_admin_nodes', []) == [] and not any(k in existing for k in CONTROLLERS))
    merged = dict(existing, home_admin_nodes=[node])
    if selection is not None:
        from myapp.hue_bridge import HueBridge
        require(set(selection) == {'hue_bridge'})
        bridge = HueBridge(selection['hue_bridge'])
        require(bridge.lights and not bridge.scenes and not bridge.sensors)
        merged.update(selection)
    return merged


def observations(path, since=None, lights=()):
    def fresh(value):
        timestamp = datetime.fromisoformat(value).replace(tzinfo=timezone.utc).timestamp()
        return timestamp >= since and 0 <= time.time() - timestamp <= 90

    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
        require(not db.execute('SELECT 1 FROM myapp_homerule LIMIT 1').fetchone())
        require(not db.execute("SELECT 1 FROM myapp_homeevent WHERE status IN ('queued','sending') LIMIT 1").fetchone())
        if since is not None:
            row = db.execute('SELECT worker_seen FROM myapp_homestate WHERE id=1').fetchone()
            require(row and row[0] and fresh(row[0]))
            for key in lights:
                row = db.execute('SELECT observed, is_on FROM myapp_homelight WHERE key=?', (key,)).fetchone()
                require(row and row[0] and fresh(row[0]) and row[1] in (0, 1))


def prepare(candidate, selected):
    _, node = identify()
    observations(ROOT / 'data/db.sqlite3')
    pairing = document(selected, 16384) if selected else None
    merged = configure(document(ROOT / 'secrets.json'), node, pairing)
    data = json.dumps(merged, allow_nan=False, indent=2).encode('utf-8')
    require(len(data) <= 65536)
    with candidate.open('xb') as target:
        target.write(data)
        target.flush()
        os.fsync(target.fileno())


def verify(since):
    host, node = identify()
    config = document(ROOT / 'secrets.json')
    if not since:
        configure(config, node, None)
        return
    require(config['home_admin_nodes'] == [node])
    lights = config.get('hue_bridge', {}).get('lights', {})
    observations(ROOT / 'data/db.sqlite3', since, lights)
    admin = get_page(host, '/control/admin/')
    controller = 'Hue Bridge' if lights else 'Not connected'
    require('<h1>Den Admin</h1>' in admin and 'Routine worker checked in at ' in admin)
    require(f'<strong>{controller}</strong>' in admin)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--candidate')
    parser.add_argument('--selection', type=Path)
    parser.add_argument('--since', type=int, default=0)
    args = parser.parse_args()
    try:
        sys.path.insert(0, str(Path(sys.executable).parents[2]))
        if args.candidate:
            require(re.fullmatch(r'home-[0-9a-f]{32}\.pending', args.candidate))
            prepare(ROOT / args.candidate, args.selection)
            return 0
        deadline = time.monotonic() + 55
        while True:
            try:
                verify(args.since)
                return 0
            except (ValueError, OSError, HTTPException, sqlite3.Error):
                if time.monotonic() >= deadline:
                    return 1
                time.sleep(2)
    except Exception:
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
