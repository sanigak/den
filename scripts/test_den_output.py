"""DOC: den_output#verification"""
from contextlib import redirect_stdout
from email.message import Message
from io import BytesIO, StringIO
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, call, patch
import wave

if __package__:
    from . import den_output as output
else:
    import den_output as output


ORIGIN = 'https://sample.example.ts.net'
GRANT = {'csrfToken': 't'*64, 'scopes': ['speaker', 'tv_output']}
CHIME = {'event': 6, 'output': 'speaker', 'cue': 'soft'}
TV = {'event': 7, 'output': 'tv_output', 'cue': 'resume'}


def response(data, status=200):
    reply = MagicMock(status=status, headers=Message())
    reply.__enter__.return_value = reply
    reply.headers['Content-Type'] = 'application/json'
    reply.headers['Set-Cookie'] = 'csrftoken=' + 's'*32 + '; Path=/; Secure'
    reply.read.return_value = json.dumps(data).encode()
    return reply


class OutputTest(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(output.os.environ, LOCALAPPDATA=str(self.temp)))
        self.remote = self.enterContext(patch.object(output, 'HTTPSConnection'))
        self.local = self.enterContext(patch.object(output, 'HTTPConnection'))
        self.play = self.enterContext(patch.object(output, '_play'))
        self.browser = self.enterContext(patch.object(output.os, 'startfile', create=True))
        self.launch = self.enterContext(patch.object(output.subprocess, 'Popen'))
        self.sleep = self.enterContext(patch.object(output.time, 'sleep'))
        self.stdout = self.enterContext(redirect_stdout(StringIO()))

    def test_gentle_in_memory_only(self):
        files = {output.chime(key) for key in output.CHIMES}
        self.assertEqual(len(files), 3)
        for data in files:
            with wave.open(BytesIO(data), 'rb') as wav:
                self.assertEqual(wav.getparams()[:3], (1, 2, 22050))
                self.assertLess(wav.getnframes(), 30000)
                raw = wav.readframes(wav.getnframes())
                peak = max(abs(k) for k, in struct.iter_unpack('<h', raw))
                self.assertTrue(1000 <= peak <= 5400)
        self.play.assert_not_called()
        self.assertEqual(list(self.temp.iterdir()), [])

    def test_stereo_has_original_samples_and_silence_on_the_other_side(self):
        for cue in output.CHIMES:
            with wave.open(BytesIO(output.chime(cue)), 'rb') as mono:
                count = mono.getnframes()
                expected = mono.readframes(count)
            for index, side in enumerate(('left', 'right')):
                with wave.open(BytesIO(output.chime(cue, side)), 'rb') as stereo:
                    self.assertEqual(stereo.getparams()[:4], (2, 2, 22050, count))
                    raw = stereo.readframes(count)
                    channels = [b''.join(raw[k:k+2] for k in range(start, len(raw), 4)) for start in (0, 2)]
                    self.assertEqual(channels[index], expected)
                    self.assertEqual(channels[1-index], bytes(len(expected)))
        with self.assertRaises(ValueError):
            output.chime('soft', 'center')
        self.play.assert_not_called()

    def test_stereo_check_is_local_confirmed_and_stops_on_failure(self):
        with (patch.object(output.sys, 'platform', 'win32'),
              patch.object(output.den_agent, 'private_origin') as origin,
              patch('builtins.input', side_effect=['T', 'no', 't', 'YES', 't', 'yes'])):
            self.assertEqual(output.main(), 0)
            self.play.assert_not_called()
            self.assertEqual(output.main(), 0)
            self.assertEqual(self.play.call_args_list, [call('soft', 'left'), call('soft', 'right')])
            self.play.reset_mock()
            self.play.side_effect = RuntimeError()
            self.assertEqual(output.main(), 1)
            self.play.assert_called_once_with('soft', 'left')
            origin.assert_not_called()
        self.remote.assert_not_called()
        self.local.assert_not_called()
        self.launch.assert_not_called()
        self.assertEqual(list(self.temp.iterdir()), [])

    def test_stereo_is_an_explicit_session_choice(self):
        with (patch.object(output.sys, 'platform', 'win32'),
              patch.object(output.den_agent, 'private_origin', return_value=ORIGIN),
              patch('builtins.input', side_effect=['4', 'no', '1', 'yes', '4', 'yes', '5', 'yes']),
              patch.object(output.Receiver, 'watch', autospec=True, return_value=0) as watch):
            self.assertEqual(output.main(), 0)
            watch.assert_not_called()
            for stereo, scopes in [(False, {'speaker'}), (True, {'speaker'}), (True, {'speaker', 'tv_output'})]:
                self.assertEqual(output.main(), 0)
                receiver = watch.call_args.args[0]
                self.assertIs(receiver.stereo, stereo)
                self.assertEqual(receiver.enabled, scopes)
        self.play.assert_not_called()

    def test_manual_selection_and_confirmation(self):
        with (patch.object(output.sys, 'platform', 'win32'),
              patch.object(output.den_agent, 'private_origin', return_value=ORIGIN),
              patch('builtins.input', side_effect=['q', '3', 'no', '2', 'yes']),
              patch.object(output.Receiver, 'watch', autospec=True, return_value=0) as watch):
            self.assertEqual(output.main(), 0)
            self.assertEqual(output.main(), 0)
            watch.assert_not_called()
            self.assertEqual(output.main(), 0)
            self.assertEqual(watch.call_args.args[0].enabled, {'tv_output'})
        self.remote.assert_not_called()
        self.local.assert_not_called()

    def test_delivery_and_no_replay_after_lost_ack(self):
        receiver = output.Receiver(ORIGIN, ['speaker'])
        client = self.remote.return_value
        command = {'ok': True, 'command': CHIME}
        client.getresponse.side_effect = [
            response(GRANT), response(command), response(GRANT), TimeoutError('private'),
            response(GRANT), response(command), response(GRANT), response({'ok': True, 'command': None})]
        with self.assertRaises(TimeoutError):
            receiver.once()
        receiver.once()
        receiver.once()
        self.play.assert_called_once_with('soft', None)
        self.local.assert_not_called()
        for request in client.request.call_args_list:
            self.assertEqual(request.args[1], '/control/output/')
        calls = client.request.call_args_list
        self.assertEqual(calls[1].kwargs['body'], b'action=poll&speaker=1')
        self.assertEqual(calls[3].kwargs['body'], b'action=ack&event=6&result=played')
        self.assertEqual(calls[3].kwargs['headers']['X-CSRFToken'], 't'*64)
        self.assertEqual(calls[3].kwargs['headers']['Origin'], ORIGIN)

    def test_stereo_poll_and_delivery_with_and_without_channel(self):
        receiver = output.Receiver(ORIGIN, ['speaker'], stereo=True)
        client = self.remote.return_value
        for number, channel in enumerate(('left', 'right', None), start=1):
            job = dict(CHIME, event=number)
            if channel:
                job['channel'] = channel
            client.getresponse.side_effect = [
                response(GRANT), response({'ok': True, 'command': job}), response(GRANT), response({'ok': True})]
            receiver.once()
            self.play.assert_called_with('soft', channel)
            calls = client.request.call_args_list
            self.assertEqual(calls[-3].kwargs['body'], b'action=poll&speaker=1&stereo=1')
            self.assertEqual(calls[-1].kwargs['body'], f'action=ack&event={number}&result=played'.encode())
        self.assertEqual(self.play.call_count, 3)

    def test_channel_is_strictly_limited_to_stereo_speaker_sessions(self):
        with self.assertRaises(ValueError):
            output.Receiver(ORIGIN, ['tv_output'], stereo=True)
        client = self.remote.return_value
        receiver = output.Receiver(ORIGIN, ['speaker', 'tv_output'], stereo=True)
        invalid = [dict(CHIME, channel=side) for side in (None, 'Left', 'both', '', [], {}, 1, True)]
        for job in [*invalid, dict(TV, channel='left'), dict(CHIME, channel='right', extra='x')]:
            client.getresponse.side_effect = [response(GRANT), response({'ok': True, 'command': job})]
            with self.assertRaises(ValueError):
                receiver.once()
        client.getresponse.side_effect = [
            response(GRANT), response({'ok': True, 'command': dict(CHIME, channel='left')})]
        with self.assertRaises(ValueError):
            output.Receiver(ORIGIN, ['speaker']).once()
        self.play.assert_not_called()
        self.local.assert_not_called()

    def test_refuse_malformed_scopes_commands_and_redirects(self):
        receiver = output.Receiver(ORIGIN, ['speaker'])
        client = self.remote.return_value
        for scopes in (None, [], ['tv_output'], ['speaker', 'camera'], ['speaker', 'speaker'], [[]]):
            client.getresponse.side_effect = [response({**GRANT, 'scopes': scopes})]
            with self.assertRaises(ValueError):
                receiver.once()
        for job in (TV, [], {**CHIME, 'event': True}, {**CHIME, 'event': 0}, {**CHIME, 'event': 2**63},
                    {**CHIME, 'cue': 'resume'}, {**CHIME, 'cue': 'D:/example.wav'}, {**CHIME, 'output': []},
                    {**CHIME, 'url': 'https://example.invalid/'}):
            client.getresponse.side_effect = [response(GRANT), response({'ok': True, 'command': job})]
            with self.assertRaises(ValueError):
                receiver.once()
        for payload in ([response(GRANT, 302)], [response(GRANT), response({}, 307)]):
            client.getresponse.side_effect = payload
            with self.assertRaises(output.den_agent.Rejected):
                receiver.once()
        self.play.assert_not_called()
        self.local.assert_not_called()
        self.launch.assert_not_called()

    def test_slow_poll_discarded(self):
        receiver = output.Receiver(ORIGIN, ['speaker'])
        with (patch.object(output, '_request', return_value={'ok': True, 'command': CHIME}) as request,
              patch.object(output.time, 'monotonic', side_effect=[1, 11.001, 12])):
            receiver.once()
            receiver.once()
        self.assertEqual(request.call_count, 2)
        self.play.assert_not_called()

    def test_tv_confirmed_only_by_matching_receipt(self):
        receiver = output.Receiver(ORIGIN, ['tv_output'])
        client = self.remote.return_value
        client.getresponse.side_effect = [
            response(GRANT), response({'ok': True, 'command': TV}), response(GRANT), response({'ok': True})]
        path = self.temp / 'Den' / 'TV' / 'resume.txt'
        player = {'player': 'den-tv-v1', 'active': True, 'receipt': ''}

        def receipt():
            if path.exists():
                return response({**player, 'receipt': path.read_text()})
            return response(player)

        station = self.local.return_value
        station.getresponse.side_effect = receipt
        receiver.once()
        self.assertFalse(path.exists())
        self.assertEqual(client.request.call_args.kwargs['body'], b'action=ack&event=7&result=resumed')
        self.local.assert_called_with('127.0.0.1', 8765, timeout=2.5)
        station.request.assert_called_with('GET', '/api/player', headers={'X-Den-Player': 'status'})
        self.browser.assert_not_called()
        self.launch.assert_not_called()
        self.play.assert_not_called()

    def test_tv_launch_only_if_absent_then_cleanup(self):
        tv = output.LocalTV()
        self.launch.return_value.poll.return_value = None
        with (patch.object(Path, 'is_file', return_value=True),
              patch.object(output.secrets, 'token_hex', return_value='c'*32),
              patch.object(output, '_status', side_effect=[ConnectionRefusedError(),
                           {'active': False}, {'receipt': ''}, {'receipt': 'c'*32}])):
            tv.resume()
            tv.close()
        self.browser.assert_called_once_with('http://127.0.0.1:8765/')
        self.assertEqual(Path(self.launch.call_args.args[0][-1]).name, 'station.py')
        self.launch.return_value.terminate.assert_called_once()
        self.assertFalse((self.temp / 'Den' / 'TV' / 'resume.txt').exists())

    def test_local_failure_private_log_and_failed_ack(self):
        receiver = output.Receiver(ORIGIN, ['tv_output'])
        client = self.remote.return_value
        client.getresponse.side_effect = [
            response(GRANT), response({'ok': True, 'command': TV}), response(GRANT), response({'ok': True})]
        self.local.return_value.getresponse.side_effect = TimeoutError('private')
        with output.den_agent._diagnostics(False, output=True):
            receiver.once()
        self.assertEqual(client.request.call_args.kwargs['body'], b'action=ack&event=7&result=failed')
        log = (self.temp / 'Den' / 'Logs' / 'output.log').read_text()
        for private in ('t'*64, 's'*32, 'private', ORIGIN, 'sample.example', str(self.temp)):
            self.assertNotIn(private, log + self.stdout.getvalue())
        self.assertIn('TimeoutError', log)
        self.assertIn('ack POST http=200', log)
        self.launch.assert_not_called()
        self.browser.assert_not_called()

    def test_output_log_links_valid_server_traces_on_rejection(self):
        first, second = response(GRANT), response({}, 403)
        first.headers['X-Den-Trace'] = '1234abcd5678'
        second.headers['X-Den-Trace'] = 'aaaabbbbcccc'
        self.remote.return_value.getresponse.side_effect = [first, second]
        with output.den_agent._diagnostics(False, output=True), self.assertRaises(output.den_agent.Rejected):
            output.Receiver(ORIGIN, ['speaker']).once()
        log = (self.temp / 'Den' / 'Logs' / 'output.log').read_text()
        self.assertIn('csrf GET response http=200 trace=1234abcd5678', log)
        self.assertIn('poll POST response http=403 trace=aaaabbbbcccc', log)
        self.play.assert_not_called()

    def test_watch_pacing_and_rejection(self):
        receiver = output.Receiver(ORIGIN, ['speaker'])
        with patch.object(receiver, 'once', side_effect=[OSError(), output.den_agent.Rejected(403)]):
            self.assertEqual(receiver.watch(), 1)
        self.assertTrue(7 < self.sleep.call_args.args[0] <= 8)
        self.sleep.assert_called_once()


if __name__ == '__main__':
    unittest.main()
