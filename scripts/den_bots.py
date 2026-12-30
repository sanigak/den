"""DOC: den_bots#connection"""
import argparse
import asyncio
import json
import os
from pathlib import Path
import re
import sys
import tempfile


ADVERTISEMENT = {'0000fd3d-0000-1000-8000-00805f9b34fb', '00000d00-0000-1000-8000-00805f9b34fb'}
SERVICE = 'cba20d00-224d-11e6-9fb8-0002a5d5c51b'
WRITE = 'cba20002-224d-11e6-9fb8-0002a5d5c51b'
NOTIFY = 'cba20003-224d-11e6-9fb8-0002a5d5c51b'
CODE = re.compile('[a-z][a-z0-9_-]{0,47}')
ADDRESS = re.compile('(?:[0-9A-F]{2}:){5}[0-9A-F]{2}')


def decode_advertisement(service_data):
    for uuid, data in service_data.items():
        if uuid.lower() not in ADVERTISEMENT or len(data) < 3 or data[0] & 127 != 0x48:
            continue
        battery = data[2] & 127
        if battery <= 100:
            return {'battery': battery, 'mode': 'switch' if data[1] & 128 else 'press',
                    'protected': bool(data[0] & 128 or data[1] & 32)}
    return None


def decode_info(reply):
    if len(reply) != 13 or reply[0] != 1 or reply[1] > 100 or reply[11] & 127 != 0x48:
        raise ValueError
    return {'battery': reply[1], 'mode': 'switch' if reply[12] & 128 else 'press',
            'firmware': f'{reply[2] / 10:.1f}', 'timers': reply[8]}


async def basic_info(device, client_factory):
    answer = asyncio.get_running_loop().create_future()

    def received(sender, data):
        if not answer.done():
            answer.set_result(bytes(data))

    async with asyncio.timeout(15), client_factory(device, pair=False, timeout=8) as client:
        if not client.services.get_service(SERVICE):
            raise ValueError
        await client.start_notify(NOTIFY, received)
        await client.write_gatt_char(WRITE, b'\x57\x02', response=False)
        return decode_info(await asyncio.wait_for(answer, 5))


async def discover(scanner, seconds=12):
    found = {}

    def capture(device, ad):
        info = decode_advertisement(ad.service_data)
        address = device.address.upper()
        if info and ADDRESS.fullmatch(address) and ad.rssi > -127:
            found[address] = (device, info, ad.rssi)

    async with asyncio.timeout(seconds + 10), scanner(capture):
        await asyncio.sleep(seconds)
    return found


# DOC: den_bots#registration
def _unique(items):
    if len(items) != len(dict(items)):
        raise ValueError
    return dict(items)


def read_map(path):
    try:
        with path.open('rb') as stream:
            raw = stream.read(4097)
    except FileNotFoundError:
        return {}
    if len(raw) > 4096:
        raise ValueError
    data = json.loads(raw, object_pairs_hook=_unique)
    if not isinstance(data, dict) or len(data) > 16:
        raise ValueError
    for code, address in data.items():
        if (not CODE.fullmatch(code) or not isinstance(address, str) or not ADDRESS.fullmatch(address)
                or address in ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')):
            raise ValueError
    if len(set(data.values())) != len(data):
        raise ValueError
    return data


def register(path, code, address):
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = path.with_suffix('.lock')
    with lock.open('x'):
        pass
    try:
        known = read_map(path)
        if code in known or address in known.values() or len(known) >= 16:
            raise ValueError
        with tempfile.TemporaryDirectory(dir=path.parent) as temp:
            candidate = Path(temp) / 'devices.json'
            candidate.write_text(json.dumps({**known, code: address}, indent=2) + '\n', encoding='utf-8')
            read_map(candidate)
            candidate.replace(path)
    finally:
        lock.unlink()


def ending(address):
    return address.replace(':', '')[-6:]


async def verify(entry, client_factory):
    device, info, strength = entry
    if info['protected']:
        print('Protected Bot. No connection attempted.')
        return False
    try:
        status = await basic_info(device, client_factory)
    except Exception:
        print('No verified reply. Close other Bot connections and try again.')
        return False
    print('Live reply. Battery {battery}%, {mode} mode, firmware {firmware}, '
          '{timers} timer(s).'.format(**status))
    return True


async def run(path, action, scanner, client_factory):
    known = read_map(path)
    if action.check and not known:
        print('No registered Bots yet. Scan to find one.')
        return 1
    print('Listening for SwitchBot Bots for 12 seconds...', flush=True)
    found = await discover(scanner)
    if action.check:
        success = True
        for code, address in known.items():
            print(code, end='  ', flush=True)
            if address not in found:
                print('No broadcast heard.')
                success = False
            elif not await verify(found[address], client_factory):
                success = False
        return int(not success)
    if not found:
        print('No Bot broadcasts heard. Check the CR2 and nearby app connections.')
        return 1
    names = {v: k for k, v in known.items()}
    for address, (_, info, strength) in found.items():
        print(ending(address), names.get(address, 'unassigned'), f"{info['battery']}%",
              info['mode'], f'{strength} dBm', 'protected' if info['protected'] else '')
    if action.scan:
        return 0
    if action.add:
        code, suffix = action.add
    else:
        print('Match one physical Bot first. Leave blank to exit without adding.')
        suffix = input('Six characters of the Bot to add > ').strip()
        if not suffix:
            return 0
        code = input('Unique inventory code for this Bot > ').strip()
    matches = [a for a in found if ending(a) == suffix.upper()]
    if (not CODE.fullmatch(code) or code in known or len(known) >= 16
            or len(matches) != 1 or matches[0] in names):
        print('Need a new code and exactly one unregistered matching Bot. No change.')
        return 1
    address = matches[0]
    if not await verify(found[address], client_factory):
        return 1
    register(path, code, address)
    print(f'Saved {code} locally. Connection closed.')
    return 0


def main():
    parser = argparse.ArgumentParser(description='Check SwitchBot Bots locally without moving their arms.')
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--scan', action='store_true', help='Listen only')
    group.add_argument('--check', action='store_true', help='Request live status from registered Bots')
    group.add_argument('--add', nargs=2, metavar=('CODE', 'ENDING'), help='Verify and save one known Bot')
    action = parser.parse_args()
    try:
        from bleak import BleakClient, BleakScanner
    except ImportError:
        print('Bluetooth library missing. See docs/den_bots.md.')
        return 1
    try:
        folder = Path(os.environ['LOCALAPPDATA']) / 'DenBots'
        if not folder.is_absolute() or folder.resolve().is_relative_to(Path(__file__).resolve().parents[1]):
            raise ValueError
        return asyncio.run(run(folder / 'devices.json', action, BleakScanner, BleakClient))
    except (KeyboardInterrupt, EOFError):
        return 1
    except (ValueError, KeyError, OSError):
        print('Check the local DenBots folder, device map and radio access.', file=sys.stderr)
        return 1
    except Exception:
        print('Bluetooth check failed. Check the adapter and close other connections.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
