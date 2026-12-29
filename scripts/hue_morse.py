"""DOC: hue_morse#playback"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from itertools import groupby
import re
import sys
import time

if __package__:
    from .pair_hue import HomeAssistantError, HueBridge, SetupError, load
else:
    from pair_hue import HomeAssistantError, HueBridge, SetupError, load


CODES = dict(zip('ABCDEFGHIJKLMNOPQRSTUVWXYZ',
                 '.- -... -.-. -.. . ..-. --. .... .. .--- -.- .-.. -- -. --- .--. --.- .-. ... - ..- ...- .-- -..- -.-- --..'.split(),
                 strict=True))
DIM = 85
BASE = 100


def plan(message):
    if not re.fullmatch('[a-zA-Z ]{1,2048}', message) or not message.strip():
        raise SetupError('Use English letters and spaces only, up to 2048 characters.')
    letters = {c: '0'.join('111' if s == '-' else '1' for s in code) for c, code in CODES.items()}
    units = '0000000'.join('000'.join(letters[c] for c in word) for word in message.upper().split())
    if len(units) > 12000:
        raise SetupError('Message exceeds 12,000 seconds.')
    return [(DIM if bit == '1' else BASE, len(list(run))) for bit, run in groupby(units)]


def selected(client):
    return [row for row in client._api('light') if row['id'] in client.lights.values()]


def matches(row, level):
    return (row['mode'] == 'normal' and row['on']['on'] is True
            and abs(row['dimming']['brightness'] - level) < (0.01 if level == BASE else 1.5))


def confirm_room(client, name):
    room, = [r for r in client._api('room') if r['metadata']['name'] == name]
    devices = {x['rid'] for x in room['children'] if x['rtype'] == 'device'}
    lights = [x for x in client._api('light') if x['owner']['rid'] in devices]
    if (not 1 <= len(devices) <= 4 or len(devices) != len(room['children']) or len(devices) != len(lights)
            or devices != {x['owner']['rid'] for x in lights}
            or set(client.lights.values()) != {x['id'] for x in lights}):
        raise SetupError('Select one to four lamps matching the entire room.')
    connected = {x['owner']['rid'] for x in client._api('zigbee_connectivity') if x['status'] == 'connected'}
    if not devices <= connected or not all(matches(x, BASE) for x in lights):
        raise SetupError('Use connected lamps already on at 100% in normal mode.')
    group, = [x['rid'] for x in room['services'] if x['rtype'] == 'grouped_light']
    if client._api('grouped_light', group)['owner'] != {'rid': room['id'], 'rtype': 'room'}:
        raise SetupError('Unexpected room group.')
    return group, room['id'], devices


def verify_membership(client, target):
    group, room_id, devices = target
    room = client._api('room', room_id)
    current = {row['rid'] for row in room['children'] if row['rtype'] == 'device'}
    groups = [row['rid'] for row in room['services'] if row['rtype'] == 'grouped_light']
    if current != devices or len(room['children']) != len(current) or groups != [group]:
        raise SetupError('Room changed. Playback stopped.')


def set_level(client, pool, level):
    def apply(identifier):
        client._api('light', identifier, body={
            'dimming': {'brightness': level}, 'dynamics': {'duration': 200},
        })

    list(pool.map(apply, client.lights.values()))


def verify(client, level):
    for delay in (0, .25, .4, .5):
        if delay:
            time.sleep(delay)
        rows = selected(client)
        if len(rows) != len(client.lights) or any(
                not matches(row, BASE) and not matches(row, DIM) for row in rows):
            raise SetupError('A lamp changed. Playback stopped.')
        if all(matches(row, level) for row in rows):
            return
    raise SetupError('A lamp did not reach the requested level. Playback stopped.')


# DOC: hue_morse#interruption
def restore(client):
    for delay in (.75, 1.25):
        time.sleep(delay)
        for row in selected(client):
            if matches(row, DIM):
                try:
                    client._api('light', row['id'], body={'dimming': {'brightness': BASE}})
                except HomeAssistantError:
                    continue
                time.sleep(.15)
    time.sleep(.75)
    if any(matches(row, DIM) for row in selected(client)):
        raise SetupError('A lamp is still dim. Check Hue directly.')


def play(client, room, steps):
    target = confirm_room(client, room)
    try:
        with ThreadPoolExecutor(max_workers=len(client.lights)) as pool:
            transmit(client, target, steps, pool)
    except BaseException:
        restore(client)
        raise


def transmit(client, target, steps, pool):
    previous = time.monotonic()
    pulses = 0
    for level, duration in steps:
        if time.monotonic() - previous > 12:
            raise SetupError('Unexpected delay. Playback stopped.')
        previous = time.monotonic()
        set_level(client, pool, level)
        time.sleep(.5)
        verify(client, level)
        if level == DIM:
            pulses += 1
            if pulses == 1 or pulses % 5 == 0:
                print('Verified pulses', pulses, flush=True)
        time.sleep(max(0, previous + duration - .35 - time.monotonic()))
        if duration > 1:
            verify(client, level)
        verify_membership(client, target)
        time.sleep(max(0, previous + duration - time.monotonic()))
    if time.monotonic() - previous > 12:
        raise SetupError('Unexpected delay. Playback stopped.')
    set_level(client, pool, BASE)
    time.sleep(.75)
    verify(client, BASE)
    print('Verified', pulses, 'pulses and original brightness.')


def main(argv=None):
    parser = argparse.ArgumentParser(description='Preview Morse timing or pulse one selected Hue room.')
    parser.add_argument('message')
    parser.add_argument('--source')
    parser.add_argument('--room')
    args = parser.parse_args(argv)
    try:
        steps = plan(args.message)
        print('Pulses', (len(steps) + 1) // 2, 'Minimum seconds', sum(n for _, n in steps))
        if args.source is None and args.room is None:
            return 0
        if not (args.source and args.room and sys.stdin.isatty() and sys.stdout.isatty()):
            raise SetupError('Live use needs a private interactive console, --source and --room.')
        client = HueBridge(load(args.source))
        confirm_room(client, args.room)
        print('Room', ascii(args.room), 'Lamps', len(client.lights), 'Brightness 100% to 85%.')
        if input('Press Ctrl+C to stop during playback. Type SEND to start. ') != 'SEND':
            raise SetupError('Cancelled.')
        play(client, args.room, steps)
        return 0
    except SetupError as exc:
        print(exc, file=sys.stderr)
    except (KeyboardInterrupt, EOFError):
        print('Stopped. Check the lamps in Hue.', file=sys.stderr)
    except (HomeAssistantError, OSError, ValueError, TypeError, LookupError, RecursionError):
        print('Could not confirm the room or lamp state. Check the lamps in Hue.', file=sys.stderr)
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
