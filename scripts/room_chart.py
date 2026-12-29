"""DOC: room_chart#report"""
from base64 import b64encode
from datetime import datetime, timedelta
from hashlib import sha256
from html import escape
import json
from numbers import Integral


def _text(value, empty=False):
    if not isinstance(value, str) or not value.isprintable() or (not empty and not value.strip()):
        raise ValueError('Use plain text labels without line breaks or control characters.')
    return escape(value.strip())


def _hash(content):
    return b64encode(sha256(content.encode('utf-8')).digest()).decode('ascii')


def _duration(seconds):
    hours, remainder = divmod(seconds, 3600)
    mins, secs = divmod(remainder, 60)
    return ' '.join(f'{n}{unit}' for n, unit in ((hours, 'h'), (mins, 'm'), (secs, 's')) if n) or '0s'


def _stamp(stamp, include_day):
    day = stamp.strftime('%a, %b %d, %Y · ') if include_day else ''
    clock = stamp.strftime('%I:%M:%S %p' if stamp.second else '%I:%M %p').lstrip('0')
    return day + clock


def _panel(row, number):
    if not isinstance(row, dict) or set(row) != {'title', 'note', 'start', 'minutes'}:
        raise ValueError('A chart needs only title, note, start and minutes.')
    title = _text(row['title'])
    note = _text(row['note'], empty=True)
    minutes = row['minutes']
    if not isinstance(minutes, list) or not 1 <= len(minutes) <= 1440:
        raise ValueError('Use one to 1,440 consecutive minutes per chart.')
    if any(n is not None and (not isinstance(n, Integral) or isinstance(n, bool) or not 0 <= n <= 60)
           for n in minutes):
        raise ValueError('Supply whole seconds from 0 through 60, or None for missing minutes.')
    try:
        start = datetime.fromisoformat(row['start'])
        if start.tzinfo is not None or start.isoformat(timespec='seconds') != row['start']:
            raise ValueError()
        end = start + timedelta(minutes=len(minutes))
    except (TypeError, ValueError, OverflowError):
        raise ValueError('Use a valid local start time in YYYY-MM-DDTHH:MM:SS format.') from None
    known = [int(n) for n in minutes if n is not None]
    total = sum(known)
    missing = len(minutes) - len(known)
    share = f'{100 * total / (len(known) * 60):.1f}% active' if known else 'No observations'
    detail = _duration(total) + ' active' if known else ''
    if missing:
        detail += (' · ' if detail else '') + _duration(missing * 60) + ' missing'
    return _PANEL.format(
        number=number, title=title, note=f'<p>{note}</p>' if note else '',
        start=start.isoformat(), minutes=json.dumps(minutes, default=int, separators=(',', ':')),
        span=_stamp(start, True) + ' – ' + _stamp(end, start.date() != end.date()),
        share=share, detail=detail, last=len(minutes) - 1,
    )


def render(title, summary, series):
    heading = _text(title)
    if not isinstance(summary, list) or not isinstance(series, list) or not series:
        raise ValueError('Supply a summary list and a nonempty list of charts.')
    points = ''.join(f'<li>{_text(item)}</li>' for item in summary)
    panels = '\n'.join(_panel(row, number) for number, row in enumerate(series))
    return _PAGE.format(title=heading, summary=f'<ul>{points}</ul>' if points else '', panels=panels,
                        css=_CSS, script=_SCRIPT, style_hash=_hash(_CSS), script_hash=_hash(_SCRIPT))


_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; connect-src 'none';
    base-uri 'none'; form-action 'none'; style-src 'sha256-{style_hash}'; script-src 'sha256-{script_hash}'">
<title>{title} · Den</title>
<style>{css}</style>
</head>
<body>
<main>
    <header>
        <strong><svg viewBox="0 0 28 26" width="28" height="26" aria-hidden="true">
            <path d="M2 10v6m6-11v16m6-19v22m6-17v12m6-9v6" stroke="currentColor"
                  stroke-width="3.5" stroke-linecap="round"/>
        </svg>Den <span>Room activity</span></strong>
        <small>Offline · No audio</small>
    </header>
    <h1>{title}</h1>
    {summary}
    <div class="guide">
        <div class="legend"><span>Active seconds per minute</span><span>Missing</span></div>
        <small id="instructions">Tap or drag on a chart to inspect a minute. Use arrow keys to step through time.</small>
    </div>
    <noscript>Enable JavaScript to inspect the timelines offline.</noscript>
    {panels}
    <footer>Times follow the recorder’s local clock. Percentages exclude missing minutes.
        Activity measures sound detected in the room. It cannot confirm who was present or what caused a sound.</footer>
</main>
<script>{script}</script>
</body>
</html>"""


_PANEL = """<section data-start="{start}" data-minutes="{minutes}" aria-labelledby="title{number}">
    <div class="heading">
        <div><h2 id="title{number}">{title}</h2><small>{span}</small></div>
        <div class="total"><b>{share}</b><small>{detail}</small></div>
    </div>
    {note}
    <div class="plot">
        <div class="scale" aria-hidden="true"><span>60s</span><span>30s</span><span>0s</span></div>
        <canvas role="slider" aria-valuemin="0" aria-valuemax="{last}" aria-valuenow="0"
            aria-labelledby="title{number}" aria-describedby="instructions" tabindex="0"></canvas>
        <div class="ticks" aria-hidden="true"></div>
    </div>
    <div class="controls">
        <output aria-live="off"><strong></strong><span></span></output>
        <div class="buttons">
            <button class="back" type="button" aria-label="Previous minute">←</button>
            <button class="next" type="button" aria-label="Next minute">→</button>
            <button class="zoom" type="button" aria-pressed="false">Zoom to 1 hr</button>
        </div>
    </div>
</section>"""


_CSS = """
* { box-sizing: border-box; min-width: 0; }
body { margin: 0; background: #fbf8f2; color: #243a34;
    font: 16px/1.48 system-ui, sans-serif; overflow-wrap: anywhere; }
main { width: min(100% - 32px, 1000px); margin: 0 auto; padding: 28px 0 38px; }
header, .heading, .guide, .controls, .buttons, .legend, header strong, output {
    display: flex; align-items: center; gap: .8rem; flex-wrap: wrap; }
header, .heading, .guide, .controls { justify-content: space-between; }
header { padding-bottom: 16px; border-bottom: 1px solid #dfddd1; }
header strong { color: #10604d; font-size: 1.22rem; gap: 10px; }
header span { margin-left: 3px; font-weight: 500; color: #57665d; font-size: .94rem; }
small, footer { color: #52635e; font-size: .87rem; }
h1, h2 { margin: 0; line-height: 1.16; letter-spacing: -.03em; text-wrap: balance; }
h1 { margin: 24px 0 17px; font-size: clamp(1.8rem, 4.8vw, 2.6rem); }
h2 { font-size: 1.25rem; }
ul { padding: 0 0 0 1.25rem; margin: 0; max-width: 83ch; }
li + li { margin-top: 5px; }
li::marker { color: #b8791d; }
.guide { margin: 26px 0 14px; gap: 6px; }
.legend { font-size: .86rem; font-weight: 600; }
.legend span::before { content: ''; display: inline-block; width: 11px; height: 11px;
    margin-right: 6px; background: #197b60; border-radius: 2px; }
.legend span + span::before {
    background: repeating-linear-gradient(135deg, #eeeae2 0 3px, #a79c8a 3px 5px); }
section { background: #fff; border: 1px solid #e4dfd4; border-radius: 20px; margin-bottom: 16px;
    padding: 21px 24px 15px; box-shadow: 0 4px 12px #49311006; break-inside: avoid; }
.heading { gap: .65rem; align-items: baseline; }
.heading small { display: block; margin-top: .25rem; }
.total { text-align: right; font-variant-numeric: tabular-nums; }
.total b { color: #11664e; font-size: 1.15rem; }
p { margin: 8px 0; font-size: .95rem; color: #41564f; }
.plot { display: grid; grid-template-columns: 2rem 1fr; gap: .4rem; margin: 20px 0 12px;
    font-variant-numeric: tabular-nums; color: #52635e; font-size: .76rem; }
.scale { display: flex; flex-direction: column; text-align: right; justify-content: space-between; line-height: 1; }
canvas { width: 100%; height: 111px; display: block; touch-action: pan-y; cursor: crosshair; }
.ticks { grid-column: 2; display: flex; justify-content: space-between; white-space: nowrap; }
.controls { border-top: 1px solid #ebe6df; padding-top: .65rem; gap: .5rem; }
output { font-size: .95rem; font-variant-numeric: tabular-nums; gap: 4px 10px; }
output strong { font-size: .93rem; }
output span { color: #704407; background: #fff0cc; font-weight: 650; padding: 3px 9px; border-radius: 7px; }
.buttons { gap: .4rem; }
button { font: inherit; min-height: 44px; min-width: 44px; padding: 6px 12px; cursor: pointer;
    border: 1px solid #cfdbd3; background: #fff; color: #155c49; border-radius: 11px; font-weight: 650; }
.zoom { font-size: .87rem; }
button:hover:enabled { background: #e7f4ea; color: #155c49; }
button[aria-pressed=true] { color: #fff; background: #146750; }
button:disabled { color: #b2bdb6; cursor: default; }
:focus-visible { outline: 3px solid #966019; outline-offset: 2px; }
footer { max-width: 80ch; padding: .5rem 0; }
@media (max-width: 650px) {
    main { width: calc(100% - 22px); padding-top: 18px; }
    header { gap: .32rem; }
    .guide { gap: .55rem; }
    .total { display: flex; align-items: baseline; gap: 0 8px; text-align: left; flex-wrap: wrap; }
    .total b { font-size: 1rem; }
    section { padding: 16px 12px 12px; border-radius: 14px; }
    .plot { grid-template-columns: 1.65rem 1fr; font-size: .7rem; }
    output { justify-content: space-between; width: 100%; }
    .buttons { width: 100%; }
    .zoom { flex: 1; }
}
@media print { .buttons, #instructions { display: none; } section { box-shadow: none; } }
"""


_SCRIPT = """
'use strict';
const clock = seconds => new Intl.DateTimeFormat('en-US', {
    hour: 'numeric', minute: '2-digit', second: seconds ? '2-digit' : undefined,
    hour12: true, timeZone: 'UTC'
});
const date = new Intl.DateTimeFormat('en-US', {month: 'short', day: 'numeric', timeZone: 'UTC'});
for (const section of document.querySelectorAll('section')) {
    const select = q => section.querySelector(q);
    const canvas = select('canvas'), ctx = canvas.getContext('2d');
    const back = select('.back'), next = select('.next'), zoom = select('.zoom');
    const data = JSON.parse(section.dataset.minutes);
    const start = Date.parse(section.dataset.start + 'Z');
    const format = clock(start % 60000 !== 0);
    const instant = i => start + i * 60000;
    const label = i => format.format(instant(i));
    const n = data.length;
    let minute = 0, offset = 0, width = n;
    zoom.hidden = n <= 60;

    function draw() {
        const w = canvas.clientWidth, h = canvas.clientHeight;
        if (!w || !h) return;
        const scale = window.devicePixelRatio || 1;
        const pixels = Math.max(width, Math.round(w * scale));
        const rows = Math.round(h * scale);
        if (canvas.width !== pixels || canvas.height !== rows) {
            canvas.width = pixels;
            canvas.height = rows;
        }
        ctx.setTransform(pixels / w, 0, 0, rows / h, 0, 0);
        ctx.fillStyle = '#f6faf7';
        ctx.fillRect(0, 0, w, h);
        ctx.fillStyle = '#cadbd0';
        for (const y of [0, h / 2, h - 1]) ctx.fillRect(0, Math.floor(y), w, 1);
        const col = w / width;
        const x = i => Math.round((i - offset) * pixels / width) * w / pixels;
        for (let i = offset; i < offset + width; i++) {
            const left = x(i), size = x(i + 1) - left;
            if (data[i] === null) {
                let j = i + 1;
                while (j < offset + width && data[j] === null) j++;
                ctx.save();
                ctx.fillStyle = '#eeeae2';
                ctx.fillRect(left, 0, x(j) - left, h);
                ctx.beginPath();
                ctx.rect(left, 0, x(j) - left, h);
                ctx.clip();
                ctx.strokeStyle = '#c1b8a8';
                ctx.beginPath();
                for (let k = left; k < x(j) + h; k += 7) {
                    ctx.moveTo(k, 0);
                    ctx.lineTo(k - h, h);
                }
                ctx.stroke();
                ctx.restore();
                i = j - 1;
            } else if (data[i]) {
                const height = data[i] * h / 60;
                ctx.fillStyle = '#197b60';
                ctx.fillRect(left, h - height, size - (size >= 4 ? 1 : 0), height);
            }
        }
        ctx.fillStyle = '#b46508';
        const pos = (minute - offset + .5) * col;
        ctx.fillRect(Math.max(0, Math.min(w - 2, pos - 1)), 0, 2, h);
        const parts = w > 650 ? 6 : w > 410 ? 4 : w > 220 ? 2 : 1;
        const labels = [];
        for (let i = 0; i <= Math.min(parts, width); i++) {
            const stamp = document.createElement('span');
            stamp.textContent = label(offset + Math.round(i * width / Math.min(parts, width)));
            labels.push(stamp);
        }
        select('.ticks').replaceChildren(...labels);
    }

    function inspect(i) {
        minute = Math.max(0, Math.min(n - 1, i));
        if (minute < offset || minute >= offset + width) {
            offset = Math.max(0, Math.min(n - width, minute - Math.floor(width / 2)));
        }
        const when = date.format(instant(minute)) + ' · ' + label(minute);
        const text = data[minute] === null ? 'Missing' : data[minute] + 's active';
        select('output strong').textContent = when;
        select('output span').textContent = text;
        canvas.setAttribute('aria-valuenow', String(minute));
        canvas.setAttribute('aria-valuetext', when + ', ' + text);
        back.disabled = minute === 0;
        next.disabled = minute === n - 1;
        draw();
    }

    function point(event) {
        const box = canvas.getBoundingClientRect();
        const index = Math.floor((event.clientX - box.left) / box.width * width);
        inspect(offset + Math.max(0, Math.min(width - 1, index)));
    }
    canvas.addEventListener('pointerdown', event => {
        canvas.setPointerCapture(event.pointerId);
        canvas.focus({preventScroll: true});
        point(event);
    });
    canvas.addEventListener('pointermove', event => {
        if (event.pointerType === 'mouse' || canvas.hasPointerCapture(event.pointerId)) point(event);
    });
    canvas.addEventListener('keydown', event => {
        const keys = {ArrowLeft: minute - 1, ArrowRight: minute + 1, ArrowDown: minute - 1,
            ArrowUp: minute + 1, PageDown: minute - 60, PageUp: minute + 60, Home: 0, End: n - 1};
        if (Object.hasOwn(keys, event.key)) {
            event.preventDefault();
            inspect(keys[event.key]);
        }
    });
    back.addEventListener('click', () => inspect(minute - 1));
    next.addEventListener('click', () => inspect(minute + 1));
    zoom.addEventListener('click', () => {
        width = width === n ? 60 : n;
        offset = Math.max(0, Math.min(n - width, minute - Math.floor(width / 2)));
        zoom.textContent = width === n ? 'Zoom to 1 hr' : 'Full timeline';
        zoom.setAttribute('aria-pressed', String(width !== n));
        inspect(minute);
    });
    new ResizeObserver(draw).observe(canvas);
    inspect(0);
}
"""
