"""DOC: pc_signals#verification"""
import ctypes as C
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch

if __package__:
    from . import den_agent, pc_signals as pc
else:
    import den_agent
    import pc_signals as pc


class Signals(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(pc.os.environ, LOCALAPPDATA=str(self.temp)))
        self.api = {}
        self.lookup = self.enterContext(patch.object(pc, '_api',
            side_effect=lambda dll, name, *args: self.api[name]))
        self.enterContext(patch.object(pc.time, 'sleep'))
        self.http = self.enterContext(patch.object(pc, 'HTTPConnection'))
        self.enterContext(patch.object(pc.C, 'windll', create=True))

    def test_no_implicit_probes(self):
        self.assertEqual(pc.sample(['power', 'door_candidate', 'ambient_light']), {})
        self.lookup.assert_not_called()
        self.http.assert_not_called()

    def test_display_notification_and_lock(self):
        data = pc._SessionPrefix(1, 0, 0)
        setting = pc._Setting(pc.SESSION_DISPLAY, 4, 2)

        def session(server, current, kind, buf, size):
            self.assertEqual((current, kind), (0xffffffff, 25))
            buf._obj.value = C.addressof(data)
            size._obj.value = C.sizeof(data)
            return True

        def register(guid, mode, sub, handle):
            handle._obj.value = 1234
            sub._obj.callback(None, 0x8013, C.addressof(setting))
            return 0

        free, unregister = MagicMock(), MagicMock(return_value=0)
        self.api.update(WTSQuerySessionInformationW=session, WTSFreeMemory=free,
                        PowerSettingRegisterNotification=register, PowerSettingUnregisterNotification=unregister)
        self.assertEqual(pc.sample(['display']), {'display': 'locked'})
        unregister.assert_not_called()
        data.flags = 1
        for raw, expected in [(2, 'on'), (1, 'on'), (0, 'off')]:
            setting.value = raw
            self.assertEqual(pc.sample(['display']), {'display': expected})
        data.flags = 0xffffffff
        self.assertEqual(pc.sample(['display']), {})
        self.assertEqual(free.call_count, 5)
        self.assertEqual(unregister.call_count, 3)

    def test_meter_and_cleanup(self):
        def capture(handle):
            def write(*args):
                args[-1]._obj.value = handle
                return 0
            return write

        def peak(meter, value):
            value._obj.value = next(signal)
            return 0

        def method(ptr, index, *types):
            if index == 2:
                return lambda handle: released.append(handle.value)
            return {1: endpoint, 2: capture(3), 3: peak}[ptr.value]

        endpoint = MagicMock(side_effect=capture(2))
        self.api.update(CoInitializeEx=lambda *_: 0, CoUninitialize=MagicMock(), CoCreateInstance=capture(1))
        with patch.object(pc, '_method', side_effect=method):
            for values, expected in [([0]*9, 'silent'), ([0, .005], 'playing'), ([float('nan')], None)]:
                released, signal = [], iter(values)
                self.assertEqual(pc.sample(['audio']).get('audio'), expected)
                self.assertEqual(endpoint.call_args.args[1:3], (0, 1))
                self.assertEqual(released, [3, 2, 1])
            self.assertEqual(self.api['CoUninitialize'].call_count, 3)

    def test_fullscreen_secondary_monitor_and_window_change(self):
        def monitor(hwnd, data):
            data._obj.bounds = pc._Rect(-1920, 0, 0, 1080)
            return 1

        def client(hwnd, rect):
            rect._obj.right, rect._obj.bottom = 1920, height
            return 1

        def point(hwnd, top):
            top._obj.x = -1920
            return 1

        self.api.update(GetForegroundWindow=lambda: 5, GetDesktopWindow=lambda: 0, GetShellWindow=lambda: 1,
                        GetClientRect=client, ClientToScreen=point, MonitorFromWindow=lambda *_: 2,
                        GetMonitorInfoW=monitor)
        for height, expected in [(1080, 'yes'), (1024, 'no')]:
            self.assertEqual(pc.sample(['fullscreen']), {'fullscreen': expected})
        self.api['GetForegroundWindow'] = MagicMock(side_effect=[5, 6])
        self.assertEqual(pc.sample(['fullscreen']), {})

    def test_gaming_allowlist_and_private_log(self):
        def owner(hwnd, pid):
            pid._obj.value = 4321
            return 1

        def query(handle, flags, buf, size):
            buf.value = 'D:\\private\\Example-App.EXE'
            return 1

        self.api.update(GetForegroundWindow=lambda: 5, GetWindowThreadProcessId=owner,
                        OpenProcess=lambda *_: 12, QueryFullProcessImageNameW=query, CloseHandle=MagicMock())
        self.assertEqual(pc.sample(['gaming']), {})
        games = pc.game_path()
        games.parent.mkdir()
        for invalid in ('', 'bad', 'bad*game.exe', 'D:\\example.exe', 'a'*16385):
            games.write_text(invalid)
            self.assertEqual(pc.sample(['gaming']), {})
        self.api['CloseHandle'].assert_not_called()
        games.write_text('other.exe')
        self.assertEqual(pc.sample(['gaming']), {'gaming': 'no'})
        games.write_text('# List\nexample-app.exe\n')
        with den_agent._diagnostics(False):
            self.assertEqual(den_agent.sample(['gaming']), {'gaming': 'yes'})
            self.api['QueryFullProcessImageNameW'] = MagicMock(side_effect=PermissionError('private'))
            self.assertEqual(den_agent.sample(['gaming']), {})
        self.assertEqual(self.api['CloseHandle'].call_count, 3)
        log = (games.parent / 'Logs' / 'pc.log').read_text()
        for text in ('available=True', 'available=False', 'PermissionError', 'elapsed_ms=', 'channel=gaming'):
            self.assertIn(text, log)
        for text in ('example', '.exe', 'private', '4321', 'yes', str(self.temp)):
            self.assertNotIn(text, log)

    def test_tv_two_fixed_player_ports(self):
        self.http.side_effect = [ConnectionRefusedError(), ConnectionRefusedError()]
        self.assertEqual(pc.sample(['den_tv']), {'den_tv': 'stopped'})
        self.assertEqual([c.args for c in self.http.call_args_list], [('127.0.0.1', 8765), ('127.0.0.1', 18765)])
        client = MagicMock()
        reply = client.getresponse.return_value.__enter__.return_value
        reply.status = 200
        reply.headers.get_content_type.return_value = 'text/html'
        reply.read.return_value = b'<title>Den TV | Sample</title><script src="/player.js">'
        self.http.side_effect = [TimeoutError(), client]
        self.assertEqual(pc.sample(['den_tv']), {'den_tv': 'running'})
        client.request.assert_called_once_with('GET', '/')
        reply.read.assert_called_once_with(1024)
        reply.status = 302
        self.http.side_effect = [client, TimeoutError()]
        self.assertEqual(pc.sample(['den_tv']), {})
        self.assertEqual(client.request.call_count, 2)

    def test_independent_failures_and_raw_text_rejection(self):
        with (patch.object(pc, '_display', side_effect=OSError('private display')),
              patch.object(pc, '_foreground', return_value={'gaming': 'Game.exe', 'title': 'private'}),
              patch.object(pc, '_audio', return_value='silent')):
            self.assertEqual(pc.sample(['audio', 'display', 'gaming']), {'audio': 'silent'})


if __name__ == '__main__':
    unittest.main()
