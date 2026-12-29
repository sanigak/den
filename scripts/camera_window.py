"""DOC: camera_listener#window"""
from concurrent.futures import ThreadPoolExecutor
import math
import time
import tkinter as tk
from tkinter import ttk

if __package__:
    from . import camera_capture as capture
    from .camera_listener import Lesson, Profile, Sender, is_fresh, private_origin
else:
    import camera_capture as capture
    from camera_listener import Lesson, Profile, Sender, is_fresh, private_origin


INK = '#173d35'
QUIET = '#48635e'
PAPER = '#f6f6f1'
WHITE = '#ffffff'
GREEN = '#126251'
AMBER = '#924313'
HOURS = {'2 minutes': 120, '15 minutes': 900, '1 hour': 3600, 'Until stopped': math.inf}
TEACH = {'clear': 'Empty chair', 'occupied': 'Seated', 'dark': 'Dark room', 'bright': 'Bright room'}
WORDS = {'clear': 'Looks clear', 'occupied': 'Likely occupied', 'unclear': 'Uncertain',
         'calibrate': 'Needs setup', 'dark': 'Dark', 'dim': 'Dim', 'bright': 'Bright'}


def font(size=14, bold=False):
    return ('Segoe UI', -size, 'bold' if bold else 'normal')


def text(parent, value='', size=14, color=INK, bold=False, **options):
    return tk.Label(parent, text=value, bg=parent['bg'], fg=color, font=font(size, bold), anchor='w',
                    justify='left', bd=0, padx=0, pady=0, **options)


def button(parent, label, fn, strong=False):
    return tk.Button(parent, text=label, command=fn, font=font(14, True),
                     fg=WHITE if strong else GREEN, bg=GREEN if strong else '#e6efeb',
                     activebackground='#d3e3de', activeforeground=INK, cursor='hand2',
                     relief='flat', bd=0, padx=11, pady=6, highlightthickness=1)


def strip(parent, top=0):
    box = tk.Frame(parent, bg=parent['bg'])
    box.pack(fill='x', pady=(top, 0))
    return box


class Window:
    def __init__(self, root):
        self.root = root
        root.title('Den Camera')
        root.configure(bg=PAPER)
        root.resizable(False, False)
        root.protocol('WM_DELETE_WINDOW', self.close)
        root.bind('<Escape>', lambda event: self.stop())
        root.report_callback_exception = self.failure
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.scan = self.source = self.sender = self.profile = self.lesson = None
        self.drag = self.photo = None
        self.area = None
        self.last, self.end = 0., 0.
        self.name = tk.StringVar()
        self.duration = tk.StringVar(value='15 minutes')
        self.region = tk.StringVar(value='desk')
        self.fields = {key: tk.BooleanVar(value=True) for key in ('ambient_light', 'desk_occupancy')}
        self.buttons = {}
        panel = tk.Frame(root, bg=PAPER, padx=18, pady=13)
        panel.pack()
        header = strip(panel)
        text(header, 'Den   /   Camera', 22, INK, True).pack(side='left')
        self.badge = text(header, size=14, color=GREEN, bold=True)
        self.badge.pack(side='right')
        bar = strip(panel, 9)
        self.select = ttk.Combobox(bar, width=29, textvariable=self.name, state='readonly', font=font())
        self.select.pack(side='left', ipady=4)
        self.refresh = button(bar, 'Refresh', self.discover)
        self.refresh.pack(side='left', padx=(6, 10))
        self.start_btn = button(bar, 'Start preview', self.start, True)
        self.start_btn.pack(side='right')
        self.limit = ttk.Combobox(bar, width=14, textvariable=self.duration, values=list(HOURS),
                                  state='readonly', font=font())
        self.limit.pack(side='right', padx=10, ipady=4)
        body = strip(panel, 12)
        left = tk.Frame(body, bg=PAPER)
        left.pack(side='left', anchor='n')
        self.canvas = tk.Canvas(left, width=480, height=360, highlightthickness=0, bg='#132e2a')
        self.canvas.pack()
        self.canvas.bind('<Button-1>', self.begin_region)
        self.canvas.bind('<B1-Motion>', self.preview_region)
        self.canvas.bind('<ButtonRelease-1>', self.finish_region)
        boxes = strip(left, 8)
        text(boxes, 'Draw a box for', 14, QUIET).pack(side='left')
        for key, label in (('desk', 'Desk'), ('wall', 'Wall')):
            tk.Radiobutton(boxes, text=label, value=key, variable=self.region, bg=PAPER,
                           fg=INK, font=font(14, True), activebackground=PAPER).pack(side='left', padx=6)
        self.cancel = button(boxes, 'Cancel sample', self.cancel_sample)
        self.cancel.pack(side='right')
        text(left, 'Keep screens and lamps outside the wall box. Redrawing it resets both\nsets of examples. Redrawing the desk box resets only the desk.', 13, QUIET).pack(anchor='w', pady=(4, 0))
        right = tk.Frame(body, bg=WHITE, padx=14, pady=11, width=332, height=456)
        right.pack(side='left', padx=(14, 0), anchor='n')
        right.pack_propagate(False)
        self.desk = self.group(right, 'Desk', 'desk', ['clear', 'occupied'],
                               'Take both examples in the same light. After moving boxes, reset the desk and repeat.')
        self.light = self.group(right, 'Relative light', 'light', ['dark', 'bright'],
                                'Optional. Sample the same wall at two light levels to tune this camera.')
        text(right, 'Only selected labels go to Den.', 14, INK, True).pack(anchor='w', pady=(9, 0))
        share = strip(right, 1)
        for key, label in [('ambient_light', 'Light'), ('desk_occupancy', 'Desk')]:
            tk.Checkbutton(share, text=label, variable=self.fields[key], command=self.unshare, bg=WHITE,
                           activebackground=WHITE, font=font(), fg=INK).pack(side='left', padx=(0, 9))
        self.share = button(share, 'Share with Den', self.toggle_share, True)
        self.share.pack(side='right')
        self.delivery = text(right, size=13, color=QUIET, wraplength=300)
        self.delivery.pack(anchor='w', pady=(6, 0))
        self.message = text(panel, size=14, color=GREEN, bold=True, wraplength=820, height=2)
        self.message.pack(fill='x', pady=(6, 0))
        self.stop('Select a camera, then start a local preview. No audio, photos or videos are saved.')
        self.discover()
        self.timer = root.after(100, self.tick)

    def group(self, parent, label, kind, keys, tip):
        line = strip(parent, 2)
        text(line, label, 15, GREEN, True).pack(side='left')
        reset = button(line, 'Reset', lambda: self.clear(kind))
        reset.configure(font=font(12), pady=2)
        reset.pack(side='right')
        self.buttons[kind] = reset
        current = text(parent, size=19, bold=True)
        current.pack(anchor='w')
        text(parent, tip, 13, QUIET, wraplength=300, height=2).pack(anchor='w', pady=(2, 5))
        row = strip(parent)
        for key in keys:
            b = button(row, TEACH[key], lambda k=key: self.learn(k))
            b.pack(side='left', padx=(0, 5), expand=True, fill='x')
            self.buttons[key] = b
        tk.Frame(parent, bg='#e0e6e0', height=1).pack(fill='x', pady=(10, 6))
        return current

    def notice(self, message, error=False):
        self.message.configure(text=message, fg=AMBER if error else GREEN)

    def discover(self):
        if self.source or self.scan:
            return
        self.refresh.configure(state='disabled', text='Searching…')
        self.start_btn.configure(state='disabled')
        self.scan = self.pool.submit(lambda: capture.devices(capture.find_ffmpeg()))

    def found(self):
        task, self.scan = self.scan, None
        self.refresh.configure(state='normal', text='Refresh')
        try:
            names = task.result()
        except (OSError, ValueError) as e:
            self.select.configure(values=())
            self.name.set('')
            self.notice(str(e) if isinstance(e, ValueError) else 'Check FFmpeg and refresh.', True)
            return
        self.select.configure(values=names)
        if self.name.get() not in names:
            self.name.set(names[0])
        self.start_btn.configure(state='normal')

    def start(self):
        if self.source or self.scan or not self.name.get():
            return
        try:
            self.profile, warning = Profile.load(self.name.get())
            self.source = capture.Camera(capture.find_ffmpeg(), self.name.get())
            self.end = time.monotonic() + HOURS[self.duration.get()]
            self.source.start()
        except (OSError, ValueError) as e:
            self.stop(str(e) if isinstance(e, ValueError) else 'Camera unavailable.', True)
            return
        self.select.configure(state='disabled')
        self.limit.configure(state='disabled')
        self.refresh.configure(state='disabled')
        self.start_btn.configure(text='Stop camera', bg=AMBER, command=self.stop)
        self.placeholder('Opening camera…')
        self.notice(warning or 'Check the wall and desk boxes. For desk setup, start with Empty chair and step away.', bool(warning))
        self.controls()

    def controls(self):
        ready = self.source and self.area and not self.lesson
        self.cancel.configure(state='normal' if self.lesson else 'disabled')
        self.share.configure(state='normal' if ready else 'disabled')
        learned = self.profile.sensor.learned() if self.profile else set()
        for key, b in self.buttons.items():
            b.configure(state='normal' if ready else 'disabled')
            if key in TEACH:
                b.configure(text=('✓ ' if key in learned else '') + TEACH[key])

    def placeholder(self, message):
        self.canvas.delete('all')
        self.canvas.create_text(240, 173, text=message, fill='#e0f2e8', font=font(23, True))
        self.canvas.create_text(240, 210, text='Private preview on this PC', fill='#b5cbc5', font=font())

    def stop(self, message='Camera off. Start preview to check the view again.', error=False):
        self.unshare()
        if self.source:
            self.source.close()
        self.source = self.profile = self.area = self.drag = self.photo = self.lesson = None
        self.last = 0.
        self.select.configure(state='readonly')
        self.limit.configure(state='readonly')
        self.refresh.configure(state='disabled' if self.scan else 'normal')
        self.start_btn.configure(text='Start preview', bg=GREEN, command=self.start,
                                 state='normal' if self.name.get() and not self.scan else 'disabled')
        self.badge.configure(text='Camera off', fg=QUIET)
        self.placeholder('Camera off')
        self.desk.configure(text='—')
        self.light.configure(text='—')
        self.controls()
        self.notice(message, error)

    def close(self):
        self.root.after_cancel(self.timer)
        self.stop()
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()

    def failure(self, *args):
        self.stop('Camera stopped after an unexpected error. Reopen Den Camera.', True)
        self.start_btn.configure(state='disabled')

    def unshare(self):
        if self.sender:
            self.sender.close()
            self.sender = None
        self.share.configure(text='Share with Den')
        self.delivery.configure(text='Sharing off. Readings expire in 30 seconds.')

    def toggle_share(self):
        if self.sender:
            self.unshare()
            return
        keys = [k for k, check in self.fields.items() if check.get()]
        try:
            self.sender = Sender(private_origin(), keys)
        except ValueError as exc:
            self.notice(str(exc), True)
            return
        self.share.configure(text='Stop sharing')
        self.notice('Sharing labels only. Press Esc to stop the camera or close this window.')

    def save(self, message):
        self.controls()
        try:
            self.profile.save(self.name.get())
        except (OSError, ValueError):
            self.notice('Setup changed for this session only. Local settings could not be saved.', True)
        else:
            self.notice(message)

    def learn(self, kind):
        self.unshare()
        self.lesson = Lesson(kind)
        self.controls()
        self.notice(self.lesson.prompt())

    def clear(self, kind):
        self.unshare()
        self.profile.sensor.reset(kind)
        self.save('Desk reset. Teach Empty chair and Seated again.' if kind == 'desk'
                  else 'Light reset. Using the default brightness scale.')

    def cancel_sample(self):
        self.lesson = None
        self.controls()
        self.notice('Sample cancelled. Previous setup kept.')

    def position(self, event):
        x, y, width, height = self.area
        return (max(0., min(1., (event.x - x) / width)), max(0., min(1., (event.y - y) / height)))

    def begin_region(self, event):
        if self.area and not self.lesson:
            self.drag = self.position(event)

    def preview_region(self, event):
        if self.drag:
            a, b = self.drag
            c, d = self.position(event)
            self.box('New', (min(a, c), min(b, d), max(a, c), max(b, d)), '#ffffff')

    def finish_region(self, event):
        if self.drag:
            a, b = self.drag
            c, d = self.position(event)
            self.drag = None
            self.canvas.delete('New')
            key = self.region.get()
            try:
                self.profile.set_region(key, (min(a, c), min(b, d), max(a, c), max(b, d)))
            except ValueError as exc:
                self.notice(str(exc), True)
                return
            self.unshare()
            self.save('Area saved on this PC. Check the examples before sharing again.')

    def box(self, label, bounds, color):
        left, top, w, h = self.area
        x, y, x1, y1 = bounds
        a, b = left + w*x, top + h*y
        self.canvas.delete(label)
        self.canvas.create_rectangle(a, b, left + w*x1, top + h*y1, width=2, outline=color, tags=label)
        self.canvas.create_rectangle(a, b, a+48, b+20, fill=color, outline=color, tags=label)
        self.canvas.create_text(a+24, b+10, text=label, fill='#122621', font=font(13, True), tags=label)

    def preview(self, frame):
        h, w = frame.shape
        step = max(math.ceil(h/360), math.ceil(w/480))
        reduced = frame[::step, ::step]
        h, w = reduced.shape
        x, y = (480-w)//2, (360-h)//2
        self.area = (x, y, w, h)
        pgm = f'P5\n{w} {h}\n255\n'.encode() + reduced.tobytes()
        self.photo = tk.PhotoImage(data=pgm, format='PPM')
        if not self.canvas.find_withtag('view'):
            self.canvas.delete('all')
            self.canvas.create_image(x, y, image=self.photo, anchor='nw', tags='view')
        else:
            self.canvas.coords('view', x, y)
            self.canvas.itemconfigure('view', image=self.photo)
        self.box('Wall', self.profile.wall, '#ffcc75')
        self.box('Desk', self.profile.desk, '#6af6d3')
        self.canvas.tag_raise('New')

    def observe(self, stamp, frame):
        if stamp - self.last > 1.6:
            self.profile.sensor.reset('history')
        self.last = stamp
        if self.profile.size(frame.shape):
            self.unshare()
            self.lesson = self.drag = None
            self.save('Camera dimensions changed. Check both boxes and repeat setup.')
        self.preview(frame)
        self.controls()
        info = self.profile.sensor.update(frame, self.profile.wall, self.profile.desk)
        light = WORDS[info['ambient_light']]
        if info['ambient_light'] != 'unclear':
            light += f"   {info['level']} / 100"
        self.light.configure(text=light)
        self.desk.configure(text=WORDS[info['desk_occupancy']])
        if self.lesson:
            kind = self.lesson.kind
            try:
                done = self.lesson.add(stamp, frame, self.profile)
            except ValueError as exc:
                self.cancel_sample()
                self.notice(str(exc), True)
            else:
                if done:
                    self.lesson = None
                    todo = {'clear', 'occupied'} - self.profile.sensor.learned()
                    message = TEACH[kind] + ' saved on this PC. '
                    if kind in ('clear', 'occupied') and todo:
                        message += 'Next, choose ' + TEACH[todo.pop()] + '.'
                    elif kind in ('dark', 'bright') and not {'dark', 'bright'} <= self.profile.sensor.learned():
                        message += 'Capture the opposite light level to activate the new scale.'
                    else:
                        message += 'Check the labels, then choose Share with Den.'
                    self.save(message)
        elif self.sender:
            self.sender.offer(stamp, info)

    def read(self):
        now = time.monotonic()
        if self.source.error:
            self.stop(self.source.error, True)
            return
        if now >= self.end:
            self.stop('Time is up. Camera off and sharing stopped.')
            return
        remaining = ''
        if math.isfinite(self.end):
            minutes, seconds = divmod(math.ceil(self.end - now), 60)
            remaining = f'   {minutes}:{seconds:02d}'
        mode = 'Sharing labels' if self.sender else 'Local only'
        self.badge.configure(text='Camera on   ·   ' + mode + remaining, fg=AMBER)
        frame = self.source.latest()
        if frame and frame[0] > self.last and is_fresh(frame[0]):
            self.observe(*frame)
        elif self.last and not is_fresh(self.last):
            self.stop('No new frames. Camera stopped. Check the camera and restart.', True)
            return
        if self.lesson:
            self.notice(self.lesson.prompt())
        if self.sender:
            self.delivery.configure(text=self.sender.result)

    def tick(self):
        if self.scan and self.scan.done():
            self.found()
        if self.source:
            self.read()
        self.timer = self.root.after(100, self.tick)


def run():
    root = tk.Tk()
    window = Window(root)
    try:
        root.mainloop()
    finally:
        if window.sender:
            window.sender.close()
        if window.source:
            window.source.close()
        window.pool.shutdown(wait=False, cancel_futures=True)
