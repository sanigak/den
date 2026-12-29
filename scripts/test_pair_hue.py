"""DOC: pair_hue#verification"""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import pair_hue as setup
else:
    import pair_hue as setup


ORIGIN = 'https://192.168.50.20'
PIN = 'a1' * 32
SECRET = 'mock-key-for-enrollment-only'
LIGHT, SKIPPED, SCENE, CONTACT = [f'00000000-0000-4000-8000-{n:012}' for n in range(4)]
INVENTORY = {'lights': {LIGHT: 'Desk', SKIPPED: 'Hall'}, 'scenes': {SCENE: 'Quiet'}, 'sensors': {CONTACT: 'Door'}}
PAIR = ['pair', ORIGIN, '--fingerprint', PIN, '--out', 'paired']
SELECT = ['select', '--source', 'paired', '--out', 'selected']


class Console(StringIO):
    def isatty(self):
        return True


class PairTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.folder = self.enterContext(patch.object(setup, 'local_folder', return_value=self.root))
        self.enterContext(patch('myapp.hue_bridge._connection', side_effect=AssertionError('Network forbidden')))
        self.probe = self.enterContext(patch.object(setup, 'probe', return_value=PIN))
        self.pair = self.enterContext(patch.object(setup, 'pair', return_value=SECRET))
        self.inventory = self.enterContext(patch.object(setup.HueBridge, 'list_resources', return_value=INVENTORY))
        self.stdout = self.enterContext(redirect_stdout(Console()))
        self.stderr = self.enterContext(redirect_stderr(Console()))
        self.enterContext(patch.object(setup.sys, 'stdin', Console()))

    def attempt(self, args, *answers, expected=1):
        with patch('builtins.input', side_effect=answers):
            self.assertEqual(setup.main(args), expected)
        logs = self.stdout.getvalue() + self.stderr.getvalue()
        for hidden in (SECRET, LIGHT, SKIPPED, SCENE, CONTACT, self.root.name):
            self.assertNotIn(hidden, logs)

    def test_probe_is_read_only(self):
        self.attempt(['probe', ORIGIN], expected=0)
        self.assertIn(PIN, self.stdout.getvalue())
        self.probe.assert_called_once_with(ORIGIN)
        self.pair.assert_not_called()
        self.inventory.assert_not_called()
        self.folder.assert_not_called()

    def test_pair_reserves_before_request_and_selects_nothing(self):
        path = setup.location('paired')

        def issue(origin, pin):
            self.assertTrue(path.is_file())
            self.assertEqual(path.stat().st_size, 0)
            return SECRET

        self.pair.side_effect = issue
        self.attempt(PAIR, 'PAIR', expected=0)
        self.pair.assert_called_once_with(ORIGIN, PIN)
        self.assertEqual(json.loads(path.read_text()), {'hue_bridge': {
            'origin': ORIGIN, 'fingerprint': PIN, 'key': SECRET, 'lights': {}, 'scenes': {}, 'sensors': {},
        }})
        self.inventory.assert_not_called()

    def test_select_requires_explicit_ids_and_save(self):
        self.attempt(PAIR, 'PAIR', expected=0)
        for answer in ('', '0=desk', '5=desk', '1=bad name', '1=desk 1=lamp', '1=desk 2=desk', '1=../bad'):
            self.attempt(SELECT, answer)
        self.attempt(SELECT, '1=desk', 'NO')
        self.assertFalse(setup.location('selected').parent.exists())
        self.attempt(SELECT, '1=desk 3=evening 4=door', 'SAVE', expected=0)
        for label in ('Desk', 'Hall', 'Quiet', 'Door'):
            self.assertIn(label, self.stdout.getvalue())
        self.assertEqual(setup.load('selected'), {
            'origin': ORIGIN, 'fingerprint': PIN, 'key': SECRET,
            'lights': {'desk': LIGHT}, 'scenes': {'evening': SCENE}, 'sensors': {'door': CONTACT},
        })
        self.assertEqual(setup.load('paired')['lights'], {})
        self.pair.assert_called_once()

    def test_existing_output_preserved(self):
        self.attempt(PAIR, 'PAIR', expected=0)
        self.attempt(PAIR)
        self.pair.assert_called_once()
        self.attempt(SELECT, '1=desk', 'SAVE', expected=0)
        self.attempt(SELECT, '2=hall', 'SAVE')
        self.assertEqual(setup.load('selected')['lights'], {'desk': LIGHT})

    def test_requires_local_interactive_confirmation(self):
        self.attempt(PAIR, 'no')
        with patch.object(setup.sys, 'stdin', StringIO('PAIR')):
            self.attempt(PAIR)
        with patch.object(setup.sys, 'stdout', StringIO()):
            self.attempt(PAIR)
        self.assertFalse(list(self.root.iterdir()))
        self.pair.assert_not_called()

    def test_reject_invalid_pins_origins_or_destinations_before_pairing(self):
        for origin in ('http://192.168.50.20', 'https://127.0.0.1', 'https://example.invalid', ORIGIN + '/'):
            self.attempt(['pair', origin, *PAIR[2:]])
        self.attempt([*PAIR[:3], 'bad', *PAIR[4:]])
        for label in ('', '..', 'path/file', 'a:stream', 'a' * 33):
            self.attempt([*PAIR[:-1], label])
        with patch.object(Path, 'mkdir', side_effect=PermissionError(SECRET)):
            self.attempt(PAIR, 'PAIR')
        self.folder.return_value = setup.PROJECT
        self.attempt(PAIR)
        self.pair.assert_not_called()

    def test_failure_does_not_echo_key_or_private_data(self):
        self.pair.side_effect = setup.HomeAssistantError(SECRET)
        self.attempt(PAIR, 'PAIR')
        self.attempt(SELECT)
        self.inventory.assert_not_called()
        self.assertEqual(setup.location('paired').read_bytes(), b'')
        self.pair.assert_called_once()

    def test_display_sanitizes_untrusted_names(self):
        self.attempt(PAIR, 'PAIR', expected=0)
        self.inventory.return_value = {**INVENTORY, 'lights': {LIGHT: SECRET + '\x1b[2J'}}
        self.attempt(SELECT, '1=desk', 'SAVE', expected=0)
        self.assertNotIn('\x1b', self.stdout.getvalue())
        self.assertIn('[hidden]', self.stdout.getvalue())

    def test_reject_oversized_or_duplicate_keys_before_inventory(self):
        path = setup.location('paired')
        path.parent.mkdir(mode=0o700)
        for bad in (b' ' * 16385, b'{"hue_bridge":{},"hue_bridge":{}}', b'{"hue_bridge":null}'):
            path.write_bytes(bad)
            self.attempt(SELECT)
        self.inventory.assert_not_called()
        self.pair.assert_not_called()


if __name__ == '__main__':
    unittest.main()
