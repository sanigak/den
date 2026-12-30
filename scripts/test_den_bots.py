"""DOC: den_bots#verification"""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import ANY, AsyncMock, MagicMock, patch

if __package__:
    from . import den_bots
else:
    import den_bots


FD3D = '0000fd3d-0000-1000-8000-00805f9b34fb'
LEGACY = '00000d00-0000-1000-8000-00805f9b34fb'
SERVICE = 'cba20d00-224d-11e6-9fb8-0002a5d5c51b'
NOTIFY = 'cba20003-224d-11e6-9fb8-0002a5d5c51b'
WRITE = 'cba20002-224d-11e6-9fb8-0002a5d5c51b'
REPLY = bytes.fromhex('01 4b 2c 64 00 00 00 a1 02 00 00 48 00')
INFO = {'battery': 75, 'mode': 'press', 'firmware': '4.4', 'timers': 2}


class BotPacketTests(unittest.TestCase):
    def test_advertisement_formats_and_flags(self):
        for uuid in (FD3D, LEGACY, FD3D.upper(), LEGACY.upper()):
            for data, battery, mode, protected in (
                ('48 40 00', 0, 'press', False),
                ('48 80 e4 01', 100, 'switch', False),
                ('c8 00 2f', 47, 'press', True),
                ('48 a0 81', 1, 'switch', True),
            ):
                with self.subTest(uuid=uuid, data=data):
                    self.assertEqual(
                        den_bots.decode_advertisement({uuid: bytes.fromhex(data)}),
                        {'battery': battery, 'mode': mode, 'protected': protected},
                    )

    def test_ignore_foreign_truncated_and_invalid_packets(self):
        for data in (
            {}, {SERVICE: b'H\x00\x64'}, {FD3D: b''}, {LEGACY: b'H\x00'},
            {FD3D: b'T\x00\x64'}, {FD3D: b'H\x00\x65'}, {LEGACY: b'H\x00\xff'},
        ):
            with self.subTest(data=data):
                self.assertIsNone(den_bots.decode_advertisement(data))

    def test_basic_info(self):
        self.assertEqual(den_bots.decode_info(REPLY), INFO)
        self.assertEqual(
            den_bots.decode_info(REPLY[:11] + b'\xc8\x80'),
            {**INFO, 'mode': 'switch'},
        )

    def test_reject_invalid_or_unrelated_info(self):
        for reply in (
            b'', b'\x07', REPLY[:-1], REPLY + b'\x00', b'\x00' + REPLY[1:],
            b'\x07' + REPLY[1:], b'\x01\x65' + REPLY[2:], REPLY[:11] + b'T\x00',
        ):
            with self.subTest(reply=reply), self.assertRaises(ValueError):
                den_bots.decode_info(reply)


class BotConnectionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.device = object()
        self.factory = MagicMock()
        self.context = self.factory.return_value
        self.client = self.context.__aenter__.return_value
        self.client.services = MagicMock()
        self.client.start_notify = AsyncMock()
        self.client.stop_notify = AsyncMock()
        self.client.write_gatt_char = AsyncMock(side_effect=self.reply)

    def reply(self, characteristic, payload, response):
        self.client.start_notify.assert_awaited_once_with(NOTIFY, ANY)
        callback = self.client.start_notify.await_args.args[1]
        callback(NOTIFY, bytearray(REPLY))

    async def test_only_get_info_without_pairing_or_movement(self):
        self.assertEqual(await den_bots.basic_info(self.device, self.factory), INFO)
        self.factory.assert_called_once_with(self.device, pair=False, timeout=8)
        self.client.services.get_service.assert_called_once_with(SERVICE)
        self.client.write_gatt_char.assert_awaited_once_with(WRITE, b'\x57\x02', response=False)
        self.context.__aexit__.assert_awaited_once()

    async def test_wrong_service_never_receives_a_command(self):
        self.client.services.get_service.return_value = None
        with self.assertRaises((ValueError, RuntimeError)):
            await den_bots.basic_info(self.device, self.factory)
        self.client.write_gatt_char.assert_not_called()
        self.context.__aexit__.assert_awaited_once()


class RegistrationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'devices.json'
        self.mac = '12:34:56:AA:BB:CC'
        self.device = SimpleNamespace(address=self.mac)
        self.bot = (self.device, den_bots.decode_advertisement({FD3D: b'H\x00\x38'}), -49)
        self.action = SimpleNamespace(check=False, scan=False, add=('sample-bot', 'aabbcc'))
        self.out = StringIO()
        self.enterContext(redirect_stdout(self.out))
        self.info = self.enterContext(patch.object(den_bots, 'basic_info', return_value=INFO))

    async def run_with(self, entries):
        with patch.object(den_bots, 'discover', return_value=entries):
            result = await den_bots.run(self.path, self.action, None, None)
        self.assertNotIn(self.mac, self.out.getvalue())
        return result

    async def test_scan_only_and_foreign_broadcasts(self):
        self.action.scan = True
        scanner = MagicMock()
        def advertisements(callback):
            for model, rssi in ((b'T', -40), (b'H', -127)):
                callback(self.device, SimpleNamespace(rssi=rssi, service_data={LEGACY: model+b'\x00\x2a'}))
            return MagicMock()
        scanner.side_effect = advertisements
        self.assertEqual(await den_bots.discover(scanner, seconds=0), {})
        self.assertEqual(await self.run_with({self.mac: self.bot}), 0)
        self.info.assert_not_called()
        self.assertFalse(self.path.exists())

    async def test_check_after_registration_and_when_offline(self):
        self.assertEqual(await self.run_with({self.mac: self.bot}), 0)
        self.assertEqual(den_bots.read_map(self.path), {'sample-bot': self.mac})
        self.assertEqual(await self.run_with({self.mac: self.bot}), 1)
        self.action.check = True
        self.assertEqual(await self.run_with({'02:12:34:AA:BB:CC': self.bot}), 1)
        self.assertEqual(await self.run_with({self.mac: self.bot}), 0)
        self.assertEqual(self.info.await_count, 2)

    async def test_ambiguous_or_protected_bot(self):
        self.assertEqual(await self.run_with({'02:12:34:AA:BB:CC': self.bot, self.mac: self.bot}), 1)
        self.bot[1]['protected'] = True
        self.assertEqual(await self.run_with({self.mac: self.bot}), 1)
        self.info.assert_not_called()
        self.assertFalse(self.path.exists())

    async def test_failed_read_stays_private_and_unregistered(self):
        self.info.side_effect = TimeoutError(self.mac)
        self.assertEqual(await self.run_with({self.mac: self.bot}), 1)
        self.assertFalse(self.path.exists())

    def test_invalid_maps_and_duplicate_registration(self):
        for content in ['[]', '{"one":"bad"}', '{"one":0,"one":"12:34:56:AA:BB:CC"}', ' '*4097]:
            self.path.write_text(content, encoding='utf-8')
            with self.assertRaises(ValueError):
                den_bots.read_map(self.path)
        self.path.write_text('{}', encoding='utf-8')
        den_bots.register(self.path, 'one', self.mac)
        with self.assertRaises(ValueError):
            den_bots.register(self.path, 'two', self.mac)
        with self.assertRaises(ValueError):
            den_bots.register(self.path, 'one', '02:12:34:AA:BB:CC')
        self.assertEqual(den_bots.read_map(self.path), {'one': self.mac})


if __name__ == '__main__':
    unittest.main()
