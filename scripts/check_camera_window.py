"""DOC: camera_listener#verification"""
from pathlib import Path
import os
import tempfile
import time
import tkinter as tk
from types import SimpleNamespace
from unittest.mock import patch

if __package__:
    from . import camera_window as ui
    from .test_desk_sensor import WALL, DESK, scene
else:
    import camera_window as ui
    from test_desk_sensor import WALL, DESK, scene


def check_layout(widget):
    for child in widget.winfo_children():
        assert child.winfo_width() + 1 >= child.winfo_reqwidth(), child.winfo_class()
        assert child.winfo_height() + 1 >= child.winfo_reqheight(), child.winfo_class()
        check_layout(child)


def main():
    with (tempfile.TemporaryDirectory() as directory,
          patch.dict(os.environ, {'LOCALAPPDATA': str(Path(directory).resolve())}),
          patch.object(ui.capture, 'find_ffmpeg', return_value='fake'),
          patch.object(ui.capture, 'devices', return_value=['Synthetic']),
          patch.object(ui.capture, 'Camera') as camera,
          patch.object(ui, 'private_origin', return_value='https://den.invalid'),
          patch.object(ui, 'Sender') as sender):
        root = tk.Tk()
        root.attributes('-alpha', 0)
        root.geometry('+4000+4000')
        window = ui.Window(root)
        try:
            root.after_cancel(window.timer)
            window.scan.result(2)
            window.found()
            camera.assert_not_called()
            window.start()
            camera.return_value.start.assert_called_once()
            camera.return_value.error = ''
            window.profile.wall = WALL
            window.profile.desk = DESK
            for key in ('clear', 'occupied', 'dark', 'bright'):
                window.learn(key)
                window.lesson.begin = 0
                for _ in range(8):
                    frame = scene(key == 'occupied', {'dark': 38, 'bright': 205}.get(key, 140))
                    window.observe(time.monotonic(), frame)
                assert key in window.profile.sensor.learned(), window.message['text']
            assert window.photo.width() == 480 and window.photo.height() == 270
            sender.assert_not_called()
            window.toggle_share()
            sender.return_value.result = 'Delivery unconfirmed. Check Tailscale and Den permissions.'
            camera.return_value.latest.return_value = time.monotonic(), scene()
            window.read()
            sender.return_value.offer.assert_called_once()
            root.update()
            check_layout(root)
            window.begin_region(SimpleNamespace(x=80, y=145))
            window.preview_region(SimpleNamespace(x=310, y=285))
            window.finish_region(SimpleNamespace(x=310, y=285))
            sender.return_value.close.assert_called_once()
            assert window.profile.sensor.learned() == {'dark', 'bright'}
            window.learn('clear')
            window.cancel_sample()
            assert window.lesson is None
            window.end = time.monotonic() - 1
            window.read()
            assert window.photo is None and window.source is None
            assert 'off' in window.badge['text']
            window.start()
            assert window.profile.sensor.learned() == {'dark', 'bright'}
            assert window.sender is None
            window.clear('light')
            assert not window.profile.sensor.learned()
            camera.return_value.error = 'Unavailable'
            window.read()
            assert window.source is None and window.photo is None
            window.start()
        finally:
            window.close()
        assert camera.return_value.close.call_count == 3
    print('Passed local preview, four examples, sharing, box edits, reload, expiry, failure and close.')


if __name__ == '__main__':
    main()
