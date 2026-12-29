"""DOC: hue_agent#running"""
import argparse
import asyncio
from contextlib import asynccontextmanager, closing
from http.client import HTTPException, HTTPSConnection
import json
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlencode

if __package__:
    from .den_agent import Rejected, csrf_headers, origin_value, read_json
else:
    from den_agent import Rejected, csrf_headers, origin_value, read_json


ROUTE = '/control/hue/'
POWER = '932c32bd-0002-47a2-835a-a8d455b859dd'
BRIGHTNESS = '932c32bd-0003-47a2-835a-a8d455b859dd'
ROOT = Path(__file__).resolve().parents[1]


def _unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError
    return data


def read_map(path):
    if not path.is_absolute() or path.resolve().is_relative_to(ROOT) or not path.is_file():
        raise ValueError
    with path.open('rb') as stream:
        raw = stream.read(4097)
    if len(raw) > 4096:
        raise ValueError
    data = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=_unique)
    if not isinstance(data, dict) or not 1 <= len(data) <= 8:
        raise ValueError
    bulbs = {}
    for key, value in data.items():
        if not re.fullmatch('[a-z][a-z0-9_-]{0,31}', key):
            raise ValueError
        if not isinstance(value, str) or not re.fullmatch('(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}', value):
            raise ValueError
        address = value.upper()
        if address in bulbs.values() or address in ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF'):
            raise ValueError
        bulbs[key] = address
    return bulbs


# DOC: hue_agent#bluetooth
class WindowsBulbs:
    def __init__(self):
        from bleak import BleakClient
        from winrt.windows.devices.bluetooth import BluetoothLEDevice
        from winrt.windows.devices.enumeration import DeviceInformation

        self.client = BleakClient
        self.device = BluetoothLEDevice
        self.information = DeviceInformation

    @asynccontextmanager
    async def connect(self, address):
        device = await self.device.from_bluetooth_address_async(int(address.replace(':', ''), 16))
        if device is None:
            raise ValueError
        with closing(device):
            info = await self.information.create_from_id_async(device.device_information.id)
            if info is None or not info.pairing.is_paired:
                raise ValueError
        async with self.client(address, pair=False, timeout=5) as bulb:
            yield bulb


async def inspect_bulb(radio, address):
    async with asyncio.timeout(10), radio.connect(address) as bulb:
        power = await bulb.read_gatt_char(POWER)
        level = await bulb.read_gatt_char(BRIGHTNESS)
        if power not in (b'\x00', b'\x01') or len(level) != 1 or level[0] > 254:
            raise ValueError
        return {'on': bool(power[0]), 'brightness': round(level[0] * 100 / 254)}


async def apply_levels(radio, bulbs, command, started):
    levels = command.get('levels')
    ttl = command.get('ttl')
    if (command.keys() != {'id', 'levels', 'ttl'} or type(ttl) is not int or not 1 <= ttl <= 60
            or not isinstance(levels, dict) or not levels or not levels.keys() <= bulbs.keys()
            or any(type(level) is not int or not 0 <= level <= 100 for level in levels.values())):
        return 'failed'
    deadline = started + ttl
    completed = 0
    wrote = False
    for key, level in levels.items():
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        writes = [(POWER, bytes([int(level > 0)]))]
        if level:
            writes.append((BRIGHTNESS, bytes([round(254 * level / 100)])))
        try:
            async with asyncio.timeout(min(remaining, 10)), radio.connect(bulbs[key]) as bulb:
                for characteristic, value in writes:
                    if time.monotonic() >= deadline:
                        raise TimeoutError
                    await bulb.write_gatt_char(characteristic, value, response=True)
                    wrote = True
            completed += 1
        except Exception:
            # Driver errors can contain private addresses. Never replay a write.
            continue
    if completed == len(levels):
        return 'sent'
    return 'partial' if wrote else 'failed'


# DOC: hue_agent#delivery
def exchange(origin, fields):
    if not origin_value(origin).startswith('https://'):
        raise ValueError
    with closing(HTTPSConnection(origin.removeprefix('https://'), timeout=5)) as client:
        headers = csrf_headers(client, origin, ROUTE)
        client.request('POST', ROUTE, body=urlencode(fields).encode('ascii'), headers=headers)
        with client.getresponse() as response:
            if response.status == 204:
                return None
            if fields['action'] != 'poll':
                raise Rejected(response.status)
            return read_json(response)


async def relay(radio, origin, bulbs, watch):
    last_id = 0
    while True:
        started = time.monotonic()
        try:
            command = exchange(origin, {'action': 'poll'})
        except (Rejected, HTTPException, OSError) as error:
            if not watch or (isinstance(error, Rejected) and error.args[0] < 500 and error.args[0] != 429):
                raise
            print('Poll unavailable. Waiting 60 seconds.', file=sys.stderr)
            await asyncio.sleep(60)
            continue
        if command is not None:
            identifier = command.get('id')
            if type(identifier) is not int or not last_id < identifier <= 2**63 - 1:
                raise ValueError
            last_id = identifier
            result = await apply_levels(radio, bulbs, command, started)
            print(f'Light command {result}.')
            exchange(origin, {'action': 'ack', 'id': identifier, 'result': result})
            if not watch:
                return 0 if result == 'sent' else 1
        elif not watch:
            print('No pending light command.')
            return 0
        await asyncio.sleep(5)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Validate the private Hue map offline by default.', allow_abbrev=False)
    parser.add_argument('--map', type=Path, required=True, help='Absolute private JSON path outside this project.')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--read', metavar='KEY', help='Read one paired bulb without changing it or contacting Den.')
    mode.add_argument('--control', action='store_true', help='Allow Den to change real paired lights.')
    parser.add_argument('--origin', type=origin_value, help='Exact trusted Den HTTPS origin for --control.')
    parser.add_argument('--watch', action='store_true', help='Continue polling instead of checking once.')
    args = parser.parse_args(argv)
    if args.control:
        if not args.origin or not args.origin.startswith('https://'):
            parser.error('--control requires --origin with the trusted Den HTTPS address.')
    elif args.origin or args.watch:
        parser.error('--origin and --watch require --control to operate real lights.')
    try:
        bulbs = read_map(args.map)
    except (ValueError, OSError, RecursionError):
        parser.error('Invalid private light map. Check path, permissions, keys and addresses.')
    if args.read is None and not args.control:
        print(f'Map verified offline for {len(bulbs)} light(s).')
        return 0
    if args.read is not None and args.read not in bulbs:
        parser.error('Select a configured light key.')
    if sys.platform != 'win32':
        parser.error('Bluetooth access requires Windows.')
    try:
        radio = WindowsBulbs()
    except (ImportError, OSError):
        print('Check the optional Bleak installation in the agent environment.', file=sys.stderr)
        return 1
    try:
        if args.read is not None:
            print(json.dumps(asyncio.run(inspect_bulb(radio, bulbs[args.read]))))
            return 0
        print('Real light control enabled. Press Ctrl+C to stop.')
        return asyncio.run(relay(radio, args.origin, bulbs, args.watch))
    except KeyboardInterrupt:
        return 0
    except Rejected as error:
        print(f'Den rejected the request (HTTP {error.args[0]}). Check agent access.', file=sys.stderr)
    except Exception:
        print('Check pairing, Den and connectivity. Verify actual light state before retrying.', file=sys.stderr)
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
