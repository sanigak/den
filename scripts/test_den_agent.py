"""DOC: den_agent#verification"""
import argparse
from contextlib import redirect_stderr, redirect_stdout
from email.message import Message
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

if __package__:
    from . import den_agent as agent
else:
    import den_agent as agent


ORIGIN = 'https://den.example.invalid'
TOKEN = 't' * 64
COOKIE = 'c' * 32


def response(status=200, data=None, cookie=COOKIE, traces=()):
    result = MagicMock(status=status, headers=Message())
    result.__enter__.return_value = result
    result.headers['Content-Type'] = 'application/json'
    result.headers['Set-Cookie'] = 'ignored=unused; Path=/'
    result.headers['Set-Cookie'] = f'csrftoken={cookie}; Path=/; Secure; SameSite=Strict'
    for trace in traces:
        result.headers['X-Den-Trace'] = trace
    result.read.return_value = data if data is not None else json.dumps({'csrfToken': TOKEN}).encode()
    return result


class SampleTests(unittest.TestCase):
    def setUp(self):
        self.win = self.enterContext(patch.object(agent.ctypes, 'windll', create=True))
        self.disk = self.enterContext(patch.object(agent.shutil, 'disk_usage'))

    def test_heartbeat(self):
        self.assertEqual(agent.sample([]), {})
        self.assertFalse(self.win.mock_calls)
        self.disk.assert_not_called()

    def test_activity_threshold_and_rollover(self):
        def last(pointer):
            self.assertEqual(pointer._obj.size, 8)
            pointer._obj.ticks = 0xfffffff0
            return 1

        self.win.user32.GetLastInputInfo.side_effect = last
        for elapsed, expected in [(299999, 'active'), (300000, 'idle')]:
            self.win.kernel32.GetTickCount.return_value = elapsed - 16
            self.assertEqual(agent.sample(['activity']), {'activity': expected})
        self.win.kernel32.GetSystemPowerStatus.assert_not_called()
        self.disk.assert_not_called()

    def test_power_and_battery_are_independent(self):
        def fill(pointer):
            pointer._obj.ac, pointer._obj.flags, pointer._obj.percent = state
            return 1

        self.win.kernel32.GetSystemPowerStatus.side_effect = fill
        state = (1, 8, 17)
        self.assertEqual(agent.sample(['battery']), {'battery': 17})
        self.assertEqual(agent.sample(['power']), {'power': 'ac'})
        state = (0, 4, 0)
        self.assertEqual(agent.sample(['power', 'battery']), {'power': 'battery', 'battery': 0})
        for state in [(255, 128, 100), (255, 255, 255), (255, 0, 101)]:
            self.assertEqual(agent.sample(['power', 'battery']), {})
        self.win.user32.GetLastInputInfo.assert_not_called()
        self.disk.assert_not_called()

    def test_disk(self):
        def directory(buf, size):
            buf.value = 'D:/Windows'
            return len(buf.value)

        self.win.kernel32.GetSystemWindowsDirectoryW.side_effect = directory
        self.disk.return_value = SimpleNamespace(free=3, total=7)
        self.assertEqual(agent.sample(['disk_free']), {'disk_free': 42})
        self.disk.assert_called_once_with('D:/Windows')
        self.disk.side_effect = OSError
        self.assertEqual(agent.sample(['disk_free']), {})

    def test_probe_failures(self):
        self.win.user32.GetLastInputInfo.return_value = 0
        self.win.kernel32.GetSystemPowerStatus.return_value = 0
        self.win.kernel32.GetSystemWindowsDirectoryW.return_value = 0
        self.assertEqual(agent.sample(agent.DEMO), {})
        self.disk.assert_not_called()


class ListenerTests(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(agent.os.environ, LOCALAPPDATA=str(self.temp)))
        self.secure = self.enterContext(patch.object(agent, 'HTTPSConnection'))
        self.dev = self.enterContext(patch.object(agent, 'HTTPConnection'))
        self.sample = self.enterContext(patch.object(agent, 'sample', return_value={}))
        self.pause = self.enterContext(patch.object(agent.time, 'sleep', side_effect=KeyboardInterrupt))
        self.enterContext(patch.object(agent.sys, 'platform', 'win32'))
        self.stdout = self.enterContext(redirect_stdout(StringIO()))
        self.stderr = self.enterContext(redirect_stderr(StringIO()))

    def test_offline_demo(self):
        self.assertEqual(agent.main([]), 0)
        self.assertEqual(json.loads(self.stdout.getvalue()), {'demo': True, 'form': agent.DEMO})
        self.stdout.seek(0)
        self.stdout.truncate()
        self.assertEqual(agent.main(['--battery']), 0)
        self.assertEqual(json.loads(self.stdout.getvalue()), {'demo': True, 'form': {'battery': 68}})
        with self.assertRaises(SystemExit):
            agent.main(['--watch'])
        self.sample.assert_not_called()
        self.dev.assert_not_called()
        self.secure.assert_not_called()
        self.assertEqual(list(self.temp.iterdir()), [])

    def test_extended_switches_and_private_bookmark(self):
        fields = list(agent.EXTRAS)
        flags = ['--' + key.replace('_', '-') for key in fields]
        self.assertEqual(agent.main(flags), 0)
        self.assertEqual(json.loads(self.stdout.getvalue())['form'], agent.EXTRAS)
        self.sample.assert_not_called()
        self.sample.return_value = agent.EXTRAS
        client = self.secure.return_value
        client.getresponse.side_effect = [response(), response(204)]
        with patch.object(Path, 'read_text', return_value='https://den.example.ts.net/\n'):
            self.assertEqual(agent.main(['--den', *flags]), 0)
        self.sample.assert_called_once_with(fields)
        self.secure.assert_called_once_with('den.example.ts.net', timeout=10)
        self.assertEqual(client.request.call_args.kwargs['body'],
                         b'display=on&audio=silent&fullscreen=no&gaming=no&den_tv=running')

    def test_preview_never_contacts_den(self):
        self.sample.return_value = {'audio': 'playing'}
        self.assertEqual(agent.main(['--preview', '--audio', '--display']), 0)
        self.assertEqual(json.loads(self.stdout.getvalue()), {'preview': True, 'form': {'audio': 'playing'}})
        self.sample.assert_called_once_with(['display', 'audio'])
        for conflict in (['--watch'], ['--quiet'], ['--den'], ['--origin', ORIGIN], ['--menu']):
            with self.assertRaises(SystemExit):
                agent.main(['--preview', *conflict])
        self.secure.assert_not_called()
        self.dev.assert_not_called()

    def test_menu_is_opt_in(self):
        self.sample.return_value = {'activity': 'idle'}
        with (patch('builtins.input', side_effect=['1 5', 'p', '', 's', '', 'w', 'no', 'q']),
              patch.object(agent, 'private_origin', return_value=ORIGIN)):
            self.assertEqual(agent.main(['--menu']), 0)
        self.sample.assert_called_once_with(['activity', 'display'])
        self.assertIn('unavailable', self.stdout.getvalue())
        self.secure.assert_not_called()
        self.dev.assert_not_called()
        with (patch('builtins.input', side_effect=['36', '3', 's', 'YES']),
              patch.object(agent, 'private_origin', return_value=ORIGIN)):
            self.secure.return_value.getresponse.side_effect = [response(), response(204)]
            self.sample.return_value = {'audio': 'silent'}
            self.assertEqual(agent.main(['--menu']), 0)
        self.sample.assert_called_with(['audio'])

    def test_quiet_delivery_and_private_diagnostics(self):
        self.sample.return_value = {'battery': 39, 'audio': 'playing'}
        self.secure.return_value.getresponse.side_effect = [
            response(), response(204), response(403), TimeoutError('private value'), response(data=b'invalid')]
        for outcome in (0, 1, 1, 1):
            self.assertEqual(agent.main(['--quiet', '--origin', ORIGIN, '--audio', '--battery']), outcome)
        self.assertEqual(self.stdout.getvalue() + self.stderr.getvalue(), '')
        log = (self.temp / 'Den' / 'Logs' / 'pc.log').read_text()
        for line in ('DEBUG', 'csrf GET accepted', 'POST http=204', 'http=403', 'TimeoutError', 'JSONDecodeError'):
            self.assertIn(line, log)
        for secret in (TOKEN, COOKIE, 'playing', 'private value', 'den.example.invalid', str(self.temp), 'battery'):
            self.assertNotIn(secret, log)
        self.assertEqual(agent.LOG.handlers, [])

    def test_pc_diagnostics_accept_single_lowercase_trace_only(self):
        self.secure.return_value.getresponse.side_effect = [
            response(traces=['123abc456def']), response(204, traces=['aaaabbbbcccc']),
            response(traces=['private']), response(403, traces=['AAAABBBBCCCC']),
            response(403, traces=['1111aaaabbbb', '1111aaaabbbb'])]
        for code in (0, 1, 1):
            self.assertEqual(agent.main(['--quiet', '--origin', ORIGIN]), code)
        log = (self.temp / 'Den' / 'Logs' / 'pc.log').read_text()
        self.assertIn('csrf GET response http=200 trace=123abc456def', log)
        self.assertIn('trace=aaaabbbbcccc', log)
        self.assertEqual(log.count('trace='), 2)
        for value in ('private', 'AAAABBBBCCCC', '1111aaaabbbb'):
            self.assertNotIn(value, log)

    def test_sensor_logs_are_opt_in_separate_and_redacted(self):
        folder = self.temp / 'Den' / 'Logs'
        self.assertFalse(agent.report_room_activity(ORIGIN, 'invalid'))
        self.assertFalse(agent.report_camera(ORIGIN, {'unexpected': 'private'}, lambda: True))
        self.assertFalse(folder.exists())
        client = self.secure.return_value
        client.getresponse.side_effect = [
            response(traces=['0011ffff2233']), response(204, traces=['4433eeee6677']),
            response(403, traces=['aaaabbbbcccc']),
            response(), TimeoutError('private hostname'),
            response(), response(), response(400, traces=['abcdabcdabcd'])]
        self.assertTrue(agent.report_room_activity(ORIGIN, 'active'))
        self.assertFalse(agent.report_room_activity(ORIGIN, 'quiet'))
        self.assertFalse(agent.report_room_activity(ORIGIN, 'quiet'))
        fields = {'ambient_light': 'bright', 'desk_occupancy': 'occupied'}
        self.assertFalse(agent.report_camera(ORIGIN, fields, lambda: False))
        self.assertFalse(agent.report_camera(ORIGIN, fields, lambda: True))
        self.assertEqual(client.request.call_count, 8)
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ['camera.log', 'room.log'])
        room = (folder / 'room.log').read_text()
        camera = (folder / 'camera.log').read_text()
        for entry in ('csrf GET response http=200 trace=0011ffff2233', 'report POST http=204',
                      'trace=4433eeee6677', 'csrf GET response http=403 trace=aaaabbbbcccc',
                      'csrf GET failed error=Rejected', 'report POST failed error=TimeoutError'):
            self.assertIn(entry, room)
            self.assertNotIn(entry, camera)
        for entry in ('sample dropped stale elapsed_ms=', 'report POST http=400', 'trace=abcdabcdabcd'):
            self.assertIn(entry, camera)
            self.assertNotIn(entry, room)
        self.assertEqual(camera.count('report POST start'), 1)
        for value in (TOKEN, COOKIE, ORIGIN, 'private hostname', 'bright', 'occupied', 'active', 'quiet'):
            self.assertNotIn(value, room + camera)
        self.assertEqual(self.stdout.getvalue() + self.stderr.getvalue(), '')
        self.assertIsNone(agent._SENSOR_LOG.get())

    def test_sensor_log_rotation_and_unavailable_folder(self):
        folder = self.temp / 'Den' / 'Logs'
        folder.mkdir(parents=True)
        path = folder / 'camera.log'
        self.secure.return_value.getresponse.side_effect = [
            reply for _ in range(5) for reply in (response(), response(204))]
        for _ in range(4):
            path.write_bytes(b'x' * (1024 * 1024))
            self.assertTrue(agent.report_camera(ORIGIN, {'ambient_light': 'dim'}, lambda: True))
        self.assertEqual(len(list(folder.glob('camera.log*'))), 4)
        with patch.dict(agent.os.environ, LOCALAPPDATA=''):
            self.assertTrue(agent.report_room_activity(ORIGIN, 'active'))
        self.assertEqual(self.stdout.getvalue() + self.stderr.getvalue(), '')

    def test_reject_unsafe_bookmark_and_missing_logs(self):
        with patch.dict(agent.os.environ, LOCALAPPDATA=''):
            for url in ('http://127.0.0.1:8080', ORIGIN, 'https://a.ts.net//', 'https://me@a.ts.net',
                        'https://bad.ts.net?query=thing.ts.net', 'https://a.ts.net:443'):
                with patch.object(Path, 'read_text', return_value=url):
                    self.assertEqual(agent.main(['--den', '--quiet']), 1)
        self.assertEqual(self.stdout.getvalue() + self.stderr.getvalue(), '')
        self.sample.assert_not_called()
        self.secure.assert_not_called()
        self.dev.assert_not_called()

    def test_invalid_origins(self):
        for origin in ('http://den.example.invalid', 'http://localhost:8085', 'http://127.0.0.1:99999',
                       'http://127.0.0.1:80', 'https://user@den.invalid', ORIGIN+'/', ORIGIN+':443',
                       ORIGIN+'?host=other', ORIGIN+'#fragment', ORIGIN+'\r\n', 'https://', 'https://a..b'):
            with self.subTest(origin=origin), self.assertRaises(argparse.ArgumentTypeError):
                agent.report(origin, [])
        self.dev.assert_not_called()
        self.secure.assert_not_called()
        self.sample.assert_not_called()

    def test_form(self):
        client = self.secure.return_value
        client.getresponse.side_effect = [response(), response(204)]
        self.sample.return_value = {'activity': 'idle', 'battery': 0, 'disk_free': 47}
        self.assertEqual(agent.main(['--origin', ORIGIN, '--activity', '--battery', '--disk-free']), 0)
        self.secure.assert_called_once_with('den.example.invalid', timeout=10)
        self.sample.assert_called_once_with(['activity', 'battery', 'disk_free'])
        get, post = client.request.call_args_list
        self.assertEqual(get.args, ('GET', '/control/listener/'))
        self.assertEqual(post.args, ('POST', '/control/listener/'))
        self.assertEqual(post.kwargs['body'], b'activity=idle&battery=0&disk_free=47')
        self.assertEqual(post.kwargs['headers'], {
            'Origin': ORIGIN, 'Referer': ORIGIN+'/control/listener/', 'Cookie': 'csrftoken='+COOKIE,
            'X-CSRFToken': TOKEN, 'Content-Type': 'application/x-www-form-urlencoded',
        })
        self.assertNotIn('idle', self.stdout.getvalue())
        client.close.assert_called_once()

    def test_development_heartbeat(self):
        client = self.dev.return_value
        client.getresponse.side_effect = [response(), response(204)]
        self.assertEqual(agent.main(['--origin', 'http://127.0.0.1:8085']), 0)
        self.sample.assert_called_once_with([])
        self.assertEqual(client.request.call_args.kwargs['body'], b'')
        self.secure.assert_not_called()

    def test_door_candidate_is_a_separate_one_shot_form(self):
        client = self.secure.return_value
        client.getresponse.side_effect = [response(), response(204)]
        self.assertTrue(agent.report_door_candidate(ORIGIN))
        self.secure.assert_called_once_with('den.example.invalid', timeout=3)
        get, post = client.request.call_args_list
        self.assertEqual(get.args, ('GET', '/control/listener/'))
        self.assertEqual(post.args, ('POST', '/control/listener/'))
        self.assertEqual(post.kwargs['body'], b'door_candidate=1')
        self.assertEqual(post.kwargs['headers'], {
            'Origin': ORIGIN, 'Referer': ORIGIN+'/control/listener/', 'Cookie': 'csrftoken='+COOKIE,
            'X-CSRFToken': TOKEN, 'Content-Type': 'application/x-www-form-urlencoded',
        })
        self.sample.assert_not_called()
        self.pause.assert_not_called()
        client.close.assert_called_once()

    def test_door_candidate_requires_explicit_host_call_and_valid_origin(self):
        for origin in (None, '', 'http://den.example.invalid', ORIGIN+'/'):
            self.assertFalse(agent.report_door_candidate(origin))
        with self.assertRaises(SystemExit):
            agent.main(['--origin', ORIGIN, '--door-candidate'])
        self.assertNotIn('door_candidate', agent.DEMO)
        self.secure.assert_not_called()
        self.dev.assert_not_called()
        self.sample.assert_not_called()

    def test_door_candidate_failure_is_silent_without_retry(self):
        client = self.secure.return_value
        for replies in ([response(403)], [response(cookie='wrong')], [response(data=b'{}')],
                        [response(), response(302)], [response(), response(429)],
                        [response(), response(503)], [response(), TimeoutError('private')]):
            client.reset_mock()
            client.getresponse.side_effect = replies
            self.assertFalse(agent.report_door_candidate(ORIGIN))
            self.assertEqual(client.request.call_count, len(replies))
            client.close.assert_called_once()
        self.sample.assert_not_called()
        self.pause.assert_not_called()
        self.assertEqual(self.stdout.getvalue() + self.stderr.getvalue(), '')

    def test_shared_json_reader(self):
        document = b'{"observed":{"state":1}}'
        self.assertEqual(agent.read_json(response(data=document), len(document)), {'observed': {'state': 1}})
        for bad in (b'{"id":1,"id":2}', b'{"observed":{"state":1,"state":2}}', b'null'):
            with self.assertRaises(ValueError):
                agent.read_json(response(data=bad))
        with self.assertRaises(ValueError):
            agent.read_json(response(data=document), len(document)-1)
        with self.assertRaises(agent.Rejected):
            agent.read_json(response(status=307))

    def test_refuse_bad_csrf_or_unregistered_node_before_sampling(self):
        for reply in (response(302), response(403), response(data=b'[]'), response(data=b'invalid'),
                      response(cookie='wrong'), response(data=b'{"csrfToken":null}'),
                      response(data=b' ' * 4097 + b'{}')):
            client = self.secure.return_value
            client.reset_mock()
            client.getresponse.return_value = reply
            self.assertEqual(agent.main(['--origin', ORIGIN, '--activity', '--watch']), 1)
            self.assertEqual(client.request.call_count, 1)
            self.sample.assert_not_called()
            self.pause.assert_not_called()
            client.close.assert_called_once()

    def test_rejected_report_stops_watch(self):
        for status in (302, 400, 403):
            client = self.secure.return_value
            client.reset_mock()
            client.getresponse.side_effect = [response(), response(status)]
            self.assertEqual(agent.main(['--origin', ORIGIN, '--watch']), 1)
            self.assertEqual(client.request.call_count, 2)
            self.pause.assert_not_called()

    def test_watch_waits_before_next_report(self):
        for outcome in (response(429), response(503), response(204), OSError('private address')):
            self.pause.reset_mock()
            self.secure.return_value.getresponse.side_effect = [response(), outcome]
            self.assertEqual(agent.main(['--origin', ORIGIN, '--watch']), 0)
            self.pause.assert_called_once_with(60)
            self.assertNotIn('private address', self.stderr.getvalue())


if __name__ == '__main__':
    unittest.main()
