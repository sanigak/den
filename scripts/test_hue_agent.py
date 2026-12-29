"""DOC: hue_agent#verification"""
import argparse
from contextlib import redirect_stderr, redirect_stdout
from email.message import Message
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, call, patch

if __package__:
    from . import hue_agent as agent
else:
    import hue_agent as agent


ORIGIN = 'https://den.example.invalid'
MAC = '12:34:56:78:9A:BC'
MAP = {'desk': MAC, 'lamp': '12:34:56:78:9A:BD'}
COMMAND = {'id': 17, 'levels': {'desk': 50}, 'ttl': 60}


def response(status=200, body=None):
    msg = MagicMock(status=status, headers=Message())
    msg.__enter__.return_value = msg
    msg.headers['Content-Type'] = 'application/json'
    msg.headers['Set-Cookie'] = 'csrftoken=' + ('c' * 32) + '; Path=/; Secure; SameSite=Strict'
    msg.read.return_value = body if body is not None else json.dumps({'csrfToken': 't' * 64}).encode()
    return msg


def fake_radio():
    radio = MagicMock()
    bulb = radio.connect.return_value.__aenter__.return_value
    bulb.write_gatt_char = AsyncMock()
    bulb.read_gatt_char = AsyncMock()
    return radio, bulb


class SettingsAndDeliveryTests(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(TemporaryDirectory())
        self.path = Path(temp).resolve() / 'sample.json'
        self.path.write_text(json.dumps(MAP), encoding='utf-8')
        self.http = self.enterContext(patch.object(agent, 'HTTPSConnection'))
        self.radio = self.enterContext(patch.object(agent, 'WindowsBulbs'))
        self.out = self.enterContext(redirect_stdout(StringIO()))
        self.err = self.enterContext(redirect_stderr(StringIO()))

    def test_offline_validation_and_explicit_consent(self):
        base = ['--map', str(self.path)]
        self.assertEqual(agent.main(base), 0)
        self.assertIn('offline', self.out.getvalue())
        self.assertNotIn(MAC, self.out.getvalue())
        for opts in (
            ['--watch'], ['--control'], ['--origin', ORIGIN], ['--origin', ORIGIN, '--watch'],
            ['--control', '--origin', 'http://127.0.0.1:8085'], ['--read', 'other'],
            ['--read', 'desk', '--control', '--origin', ORIGIN],
        ):
            with self.assertRaises(SystemExit):
                agent.main(base + opts)
        self.http.assert_not_called()
        self.radio.assert_not_called()

    def test_map_rejects_duplicates_bad_keys_and_local_files(self):
        for content in (
            '{}', '[]', 'not-json', ' ' * 4097, json.dumps({'desk': 'ff:ff:ff:ff:ff:ff'}),
            json.dumps({'desk': 1}), json.dumps({'desk': MAC, 'lamp': MAC.lower()}),
            json.dumps({'bad/path': MAC}), json.dumps({'desk': 'bad'}),
            json.dumps({f'bulb{i}': f'10:20:30:40:50:0{i}' for i in range(9)}),
            '{"desk":"12:34:56:78:9A:AB","desk":"12:34:56:78:9A:AC"}',
        ):
            self.path.write_text(content, encoding='utf-8')
            with self.assertRaises(ValueError):
                agent.read_map(self.path)
        for path in (Path(__file__).resolve(), Path('sample.json')):
            with self.assertRaises(ValueError):
                agent.read_map(path)

    def test_read_only_cli(self):
        radio, bulb = fake_radio()
        self.radio.return_value = radio
        bulb.read_gatt_char.side_effect = [bytearray([1]), bytearray([127])]
        with patch.object(agent.sys, 'platform', 'win32'):
            self.assertEqual(agent.main(['--map', str(self.path), '--read', 'desk']), 0)
        self.assertEqual(json.loads(self.out.getvalue()), {'on': True, 'brightness': 50})
        radio.connect.assert_called_once_with(MAC)
        self.assertEqual(bulb.read_gatt_char.await_args_list, [call(agent.POWER), call(agent.BRIGHTNESS)])
        bulb.write_gatt_char.assert_not_called()
        self.http.assert_not_called()

    def test_poll_and_ack_with_cookie_and_csrf(self):
        client = self.http.return_value
        client.getresponse.side_effect = [
            response(), response(body=json.dumps(COMMAND).encode()), response(), response(204),
        ]
        self.assertEqual(agent.exchange(ORIGIN, {'action': 'poll'}), COMMAND)
        self.assertIsNone(agent.exchange(ORIGIN, {'action': 'ack', 'id': 17, 'result': 'sent'}))
        self.http.assert_called_with('den.example.invalid', timeout=5)
        for index, body in enumerate([b'action=poll', b'action=ack&id=17&result=sent']):
            get, post = client.request.call_args_list[index * 2:index * 2 + 2]
            self.assertEqual(get.args, ('GET', '/control/hue/'))
            self.assertEqual(post.args, ('POST', '/control/hue/'))
            self.assertEqual(post.kwargs['body'], body)
            self.assertEqual(post.kwargs['headers'], {
                'Origin': ORIGIN, 'Referer': ORIGIN + '/control/hue/', 'X-CSRFToken': 't' * 64,
                'Cookie': 'csrftoken=' + 'c' * 32, 'Content-Type': 'application/x-www-form-urlencoded',
            })

    def test_invalid_origins_and_replies(self):
        for origin in ('http://127.0.0.1:8085', ORIGIN + '/path', 'https://user@den.invalid'):
            with self.assertRaises((argparse.ArgumentTypeError, ValueError)):
                agent.exchange(origin, {'action': 'poll'})
        self.http.assert_not_called()
        client = self.http.return_value
        for reply in (response(302), response(body=b'{}' + b' ' * 4096),
                      response(body=b'{"levels":{"x":2,"x":4}}')):
            client.getresponse.side_effect = [response(), reply]
            with self.assertRaises((agent.Rejected, ValueError)):
                agent.exchange(ORIGIN, {'action': 'poll'})
        client.getresponse.side_effect = [response(), response(204)]
        self.assertIsNone(agent.exchange(ORIGIN, {'action': 'poll'}))


class LightTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.radio, self.bulb = fake_radio()
        self.exchange = self.enterContext(patch.object(agent, 'exchange'))
        self.pause = self.enterContext(patch.object(agent.asyncio, 'sleep', new_callable=AsyncMock))
        self.enterContext(redirect_stdout(StringIO()))
        self.enterContext(redirect_stderr(StringIO()))

    async def test_pairing_check_precedes_access(self):
        radio = object.__new__(agent.WindowsBulbs)
        device = MagicMock()
        radio.device = SimpleNamespace(from_bluetooth_address_async=AsyncMock(return_value=device))
        info = SimpleNamespace(pairing=SimpleNamespace(is_paired=False))
        radio.information = SimpleNamespace(create_from_id_async=AsyncMock(return_value=info))
        radio.client = MagicMock()
        with self.assertRaises(ValueError):
            async with radio.connect(MAC):
                self.fail('Unpaired device was opened.')
        radio.client.assert_not_called()
        info.pairing.is_paired = True
        async with radio.connect(MAC):
            pass
        radio.client.assert_called_once_with(MAC, pair=False, timeout=5)
        self.assertEqual(device.close.call_count, 2)

    async def test_power_and_brightness(self):
        for level, expected in [(0, None), (1, 3), (50, 127), (100, 254)]:
            self.bulb.write_gatt_char.reset_mock()
            result = await agent.apply_levels(
                self.radio, MAP, {**COMMAND, 'levels': {'desk': level}}, time.monotonic())
            self.assertEqual(result, 'sent')
            writes = [call(agent.POWER, bytes([int(level > 0)]), response=True)]
            if expected:
                writes.append(call(agent.BRIGHTNESS, bytes([expected]), response=True))
            self.assertEqual(self.bulb.write_gatt_char.await_args_list, writes)

    async def test_reject_whole_batch_before_access(self):
        for update in (
            {'ttl': 0}, {'ttl': 61}, {'ttl': True}, {'ttl': 3.5}, {'levels': {}}, {'levels': []},
            {'levels': {'lamp': 1, 'unknown': 5}}, {'levels': {'desk': True}}, {'levels': {'desk': -1}},
            {'levels': {'lamp': 101}}, {'levels': {'lamp': '30'}}, {'extra': 'field'},
        ):
            outcome = await agent.apply_levels(self.radio, MAP, {**COMMAND, **update}, time.monotonic())
            self.assertEqual(outcome, 'failed')
        self.assertEqual(await agent.apply_levels(self.radio, MAP, COMMAND, time.monotonic() - 65), 'failed')
        self.radio.connect.assert_not_called()

    async def test_do_not_start_an_expired_write(self):
        clock = MagicMock()
        clock.monotonic.side_effect = [20, 90]
        with patch.object(agent, 'time', clock):
            self.assertEqual(await agent.apply_levels(self.radio, MAP, COMMAND, 10), 'failed')
        self.bulb.write_gatt_char.assert_not_called()

    async def test_partial_command_and_no_replays(self):
        self.bulb.write_gatt_char.side_effect = [None, OSError]
        self.exchange.side_effect = [COMMAND, None, COMMAND]
        with self.assertRaises(ValueError):
            await agent.relay(self.radio, ORIGIN, MAP, True)
        self.assertEqual(self.bulb.write_gatt_char.await_count, 2)
        self.pause.assert_awaited_once_with(5)
        self.assertEqual(self.exchange.call_args_list[1], call(ORIGIN, {'action': 'ack', 'id': 17, 'result': 'partial'}))

    async def test_nothing_pending_and_bad_ids(self):
        self.exchange.return_value = None
        self.assertEqual(await agent.relay(self.radio, ORIGIN, MAP, False), 0)
        for identifier in (True, 0, -1, 2**63, '10'):
            self.exchange.return_value = {**COMMAND, 'id': identifier}
            with self.assertRaises(ValueError):
                await agent.relay(self.radio, ORIGIN, MAP, False)
        self.radio.connect.assert_not_called()

    async def test_rejected_poll_backoff_and_failed_ack(self):
        self.exchange.side_effect = [agent.Rejected(429), COMMAND, OSError]
        with self.assertRaises(OSError):
            await agent.relay(self.radio, ORIGIN, MAP, True)
        self.pause.assert_awaited_once_with(60)
        self.radio.connect.assert_called_once_with(MAC)
        self.assertEqual(self.exchange.call_args_list[-1], call(ORIGIN, {'action': 'ack', 'id': 17, 'result': 'sent'}))

    async def test_connection_error_sends_failure(self):
        self.radio.connect.side_effect = OSError(MAC)
        self.exchange.side_effect = [COMMAND, None]
        self.assertEqual(await agent.relay(self.radio, ORIGIN, MAP, False), 1)
        self.exchange.assert_called_with(ORIGIN, {'action': 'ack', 'id': 17, 'result': 'failed'})
        self.bulb.write_gatt_char.assert_not_called()
