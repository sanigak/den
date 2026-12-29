"""DOC: pair_hue#setup"""
import argparse
import ctypes
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import sys

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / 'infonet'))
from myapp.hue_bridge import HomeAssistantError, HueBridge, _host, _pin, pair, probe


GROUPS = ('lights', 'scenes', 'sensors')
LABEL = re.compile('[a-z][a-z0-9_-]{0,31}')


class SetupError(Exception):
    pass


# DOC: pair_hue#private-storage
def local_folder():
    if sys.platform != 'win32' or sys.version_info < (3, 14):
        raise SetupError('Use Windows and Python 3.14 for private setup files.')
    folder = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 0x1c, None, 0, folder):
        raise SetupError('Local AppData is unavailable.')
    root = Path(folder.value)
    kernel = ctypes.windll.kernel32
    flags = ctypes.c_uint32()
    if (not root.is_absolute() or not re.fullmatch('[a-zA-Z]:', root.drive)
            or kernel.GetDriveTypeW(root.anchor) != 3
            or not kernel.GetVolumeInformationW(root.anchor, None, 0, None, None, ctypes.byref(flags), None, 0)
            or not flags.value & 0x8):
        raise SetupError('Use a fixed local drive supporting Windows file permissions.')
    return root


def location(label):
    if not LABEL.fullmatch(label):
        raise SetupError('Use a short lowercase file label beginning with a letter.')
    root = local_folder()
    if root.resolve(strict=True) != root or root.is_relative_to(PROJECT):
        raise SetupError('Local AppData must be outside the project without redirection.')
    return root / ('den-hue-' + label) / 'hue_bridge.json'


@contextmanager
def destination(label):
    path = location(label)
    try:
        path.parent.mkdir(mode=0o700)
        with path.open('xb') as target:
            yield target
    except FileExistsError:
        raise SetupError('Destination already exists. Choose a new output label.') from None


def save(target, config):
    HueBridge(config)
    data = json.dumps({'hue_bridge': config}, indent=2).encode('utf-8')
    target.write(data)
    target.flush()
    os.fsync(target.fileno())


def load(label):
    def unique(pairs):
        data = dict(pairs)
        if len(data) != len(pairs):
            raise ValueError
        return data

    path = location(label)
    if path.resolve(strict=True) != path or not path.is_file():
        raise SetupError('Choose the original private pairing file.')
    with path.open('rb') as source:
        payload = source.read(16385)
    if len(payload) > 16384:
        raise ValueError
    wrapper = json.loads(payload, object_pairs_hook=unique)
    if not isinstance(wrapper, dict) or set(wrapper) != {'hue_bridge'}:
        raise ValueError
    return wrapper['hue_bridge']


def confirm(prompt, word):
    if input(prompt + ' Type ' + word + ' to continue. ') != word:
        raise SetupError('Cancelled.')


def enroll(args):
    _host(args.origin)
    _pin(args.fingerprint)
    if os.path.lexists(location(args.out).parent):
        raise SetupError('Destination already exists. Choose a new output label.')
    print('Expected SHA-256', args.fingerprint)
    confirm('Verify this fingerprint independently, then press the link button on your own Bridge.', 'PAIR')
    with destination(args.out) as target:
        config = {'origin': args.origin, 'fingerprint': args.fingerprint, **{kind: {} for kind in GROUPS}}
        config['key'] = pair(args.origin, args.fingerprint)
        save(target, config)
    print('Pairing saved. No lights, scenes or sensors selected. Run select next.')


# DOC: pair_hue#selection
def choose(inventory, secret):
    rows = []
    for group in GROUPS:
        for identifier, name in sorted(inventory[group].items(), key=lambda item: item[1].casefold()):
            rows.append((group, identifier))
            print(len(rows), group, json.dumps(name.replace(secret, '[hidden]')))
    if not rows:
        raise SetupError('No supported lights, scenes or contact sensors found.')
    print('Skip ambiguous names. A scene can affect lights outside your selection.')
    answer = input('Enter number=name pairs separated by spaces, for example 1=hall 3=desk. ')
    selected = {kind: {} for kind in GROUPS}
    seen = set()
    for choice in answer.split():
        number, _, label = choice.partition('=')
        if not re.fullmatch('[1-9][0-9]{0,5}', number) or not LABEL.fullmatch(label) or int(number) > len(rows):
            raise SetupError('Invalid number or name. Use names like hall_light.')
        group, identifier = rows[int(number) - 1]
        if number in seen or label in selected[group]:
            raise SetupError('Each selection and name must be unique within its group.')
        seen.add(number)
        selected[group][label] = identifier
    if not seen:
        raise SetupError('No selection. Nothing saved.')
    return selected


def select(args):
    config = load(args.source)
    bridge = HueBridge(config)
    selected = choose(bridge.list_resources(), config['key'])
    config.update(selected)
    HueBridge(config)
    for group, items in selected.items():
        print(group, ', '.join(items).replace(config['key'], '[hidden]') or 'none')
    confirm('Save only these selections in a new private file?', 'SAVE')
    with destination(args.out) as target:
        save(target, config)
    print('Private configuration prepared. The Den service has not been changed.')


def main(argv=None):
    parser = argparse.ArgumentParser(description='Local Hue Bridge setup.')
    commands = parser.add_subparsers(dest='action', required=True)
    probe_cmd = commands.add_parser('probe', help='Read only the Bridge certificate fingerprint.')
    probe_cmd.add_argument('origin', help='Exact private IPv4 HTTPS origin without a path or port.')
    pair_cmd = commands.add_parser('pair', help='Enroll after verifying the pin and pressing the link button.')
    pair_cmd.add_argument('origin')
    pair_cmd.add_argument('--fingerprint', required=True, help='Verified lowercase SHA-256 certificate fingerprint.')
    pair_cmd.add_argument('--out', required=True, help='New private folder label.')
    select_cmd = commands.add_parser('select', help='List and choose resources without changing the lights.')
    select_cmd.add_argument('--source', required=True, help='Existing private pairing label.')
    select_cmd.add_argument('--out', required=True, help='New private folder label.')
    args = parser.parse_args(argv)
    try:
        if args.action == 'probe':
            print('Certificate SHA-256', probe(args.origin))
            return 0
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            raise SetupError('Use a local interactive console without redirection.')
        if args.action == 'pair':
            enroll(args)
        else:
            select(args)
        print('Saved under %LOCALAPPDATA%\\den-hue-' + args.out + '\\hue_bridge.json')
        return 0
    except SetupError as error:
        print(error, file=sys.stderr)
    except (KeyboardInterrupt, EOFError):
        print('Cancelled. Check any reserved output folder before trying again.', file=sys.stderr)
    except (HomeAssistantError, OSError, ValueError, RecursionError, TypeError):
        print('Setup failed. Check the address, pin, link button and private storage.', file=sys.stderr)
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
