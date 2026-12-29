"""DOC: door_review#worksheet"""
from array import array
from base64 import b64encode
from datetime import datetime
from hashlib import sha256
from html import escape
from io import BytesIO
import json
import re
import sys
import wave


RATE = 8000
BARS = 96
STAMP = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}')


def _clip(event):
    if not isinstance(event, dict) or set(event) != {'group', 'at', 'samples'}:
        raise ValueError('Each event needs a group, timestamp and samples.')
    group, at, samples = event['group'], event['at'], event['samples']
    if not isinstance(group, str) or not group.strip() or len(group) > 100 or not group.isprintable():
        raise ValueError('Use a brief group name without control characters.')
    if not isinstance(at, str) or not STAMP.fullmatch(at):
        raise ValueError('Use a local timestamp with milliseconds.')
    try:
        stamp = datetime.fromisoformat(at)
    except ValueError:
        raise ValueError('Check the date and time.') from None
    if not isinstance(samples, bytes) or len(samples) % 2 or not RATE <= len(samples) <= RATE * 10:
        raise ValueError('Supply 0.5 to 5 seconds of 8 kHz mono PCM16 bytes.')

    data = array('h', samples)
    if sys.byteorder != 'little':
        data.byteswap()
    bins = [max(map(abs, data[i * len(data) // BARS:(i + 1) * len(data) // BARS])) for i in range(BARS)]
    peak = max(bins) or 1
    bars = [max(3, round((p / peak)**0.5 * 96)) for p in bins]
    audio = BytesIO()
    with wave.open(audio, 'wb') as out:
        out.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
        out.writeframes(samples)
    return dict(group=group.strip(), at=at, day=stamp.strftime('%a, %b %d, %Y'),
                time=f'{stamp.hour % 12 or 12}:{at[14:]} {"PM" if stamp.hour >= 12 else "AM"}',
                seconds=len(data) / RATE, bars=bars, wav=b64encode(audio.getvalue()).decode('ascii'))


def _hash(text):
    return b64encode(sha256(text.encode('utf-8')).digest()).decode('ascii')


def render(events):
    if not isinstance(events, list) or not 1 <= len(events) <= 40:
        raise ValueError('Supply a list of 1 to 40 events.')
    clips = [_clip(event) for event in events]
    if len({clip['at'] for clip in clips}) != len(clips):
        raise ValueError('Each event must have a distinct timestamp.')
    payload = escape(json.dumps(clips, separators=(',', ':')), quote=False)
    return _PAGE.format(styles=_STYLES, script=_SCRIPT, payload=payload,
                        css_hash=_hash(_STYLES), js_hash=_hash(_SCRIPT))


_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; connect-src 'none'; base-uri 'none';
    form-action 'none'; media-src data:; style-src 'sha256-{css_hash}'; script-src 'sha256-{js_hash}'">
<title>Front door sounds · Den</title>
<style>{styles}</style>
</head>
<body>
<main>
    <header>
        <strong><svg viewBox="0 0 28 26" width="28" height="26" aria-hidden="true">
          <path d="M2 10v6m6-11v16m6-19v22m6-17v12m6-9v6" stroke="currentColor"
                stroke-width="3.5" stroke-linecap="round"/>
        </svg>Den</strong>
        <span>Private · Offline</span>
    </header>
    <h1>Front door sounds</h1>
    <p>Listen for your front door. Choose <b>Other</b> for nearby doors and <b>Unsure</b> if you can’t tell.</p>
    <noscript>Enable JavaScript in your browser to review clips locally.</noscript>
    <div class="row">
        <label id="count" for="progress"></label>
        <progress value="0" id="progress"></progress>
    </div>
    <section aria-label="Sound review">
        <div class="row">
            <select id="clip" aria-label="Jump to clip"></select>
            <span id="group"></span>
        </div>
        <div class="player">
            <div id="date" aria-live="polite" aria-atomic="true"></div>
            <svg id="wave" viewBox="0 0 576 100" preserveAspectRatio="none" aria-hidden="true"></svg>
            <div class="row">
                <button id="play" type="button"><span aria-hidden="true">▶</span> <span id="verb">Play clip</span></button>
                <span id="time"></span>
            </div>
        </div>
        <fieldset>
            <legend>What do you hear?</legend>
            <div id="choices">
                <button type="button" data-label="open"><kbd aria-hidden="true">1</kbd>Door opening</button>
                <button type="button" data-label="close"><kbd aria-hidden="true">2</kbd>Door closing</button>
                <button type="button" data-label="other"><kbd aria-hidden="true">3</kbd>Other</button>
                <button type="button" data-label="unsure"><kbd aria-hidden="true">4</kbd>Unsure</button>
            </div>
        </fieldset>
        <div class="row">
            <button type="button" id="previous">← Previous</button>
            <button type="button" id="clear">Clear label</button>
            <button type="button" id="next">Skip →</button>
        </div>
        <div id="status" role="status"></div>
    </section>
    <div class="foot">
        <button type="button" id="save" disabled>Download labels</button>
        <p>Save before closing. The download contains only times and labels. Skipped clips stay out.</p>
    </div>
    <details><summary>Keyboard shortcuts and privacy</summary>
        <p>Press P to play or pause, 1–4 to label and the left or right arrow to navigate.
        Choosing a label moves to the next clip. Use Previous to correct a label.</p>
        <p>This file contains private audio. Keep it on this computer and remove it after review.
        Your edits stay in this tab until you download them.</p>
    </details>
</main>
<div hidden id="events">{payload}</div>
<script>{script}</script>
</body>
</html>
"""


_STYLES = """
* { box-sizing: border-box; }
body { margin: 0; color: #233e38; background: #fcf8f2; font: 16px/1.45 system-ui, sans-serif; }
main { max-width: 760px; margin: 1.75rem auto; padding: 0 1.15rem; }
header, .row, .foot { display: flex; align-items: center; justify-content: space-between; gap: .7rem; }
header { color: #52655e; font-size: .9rem; }
header strong { display: flex; align-items: center; gap: .55rem; color: #256353; font-size: 1.5rem; }
h1 { margin: 1.2rem 0 0; font-size: clamp(1.8rem, 6vw, 2.35rem); letter-spacing: -.04em; }
p { margin: .25rem 0 1.3rem; color: #4c605b; }
progress { flex: 1; width: 100%; min-width: 30px; height: .8rem; accent-color: #29755f; }
section { margin: .8rem 0 1.2rem; padding: 1.35rem; background: white; border-radius: 22px;
          border: 1px solid #e4ded4; box-shadow: 0 5px 24px #43342009; }
#count, #group { font-size: .94rem; font-weight: 650; }
#group { text-align: right; overflow-wrap: anywhere; color: #4b615b; }
button, select { font: inherit; font-weight: 650; padding: .5rem .85rem; min-height: 46px;
                 background: #fff; color: #244e43; border: 1px solid #c8d6d1; border-radius: 11px; cursor: pointer; }
select { max-width: 53%; }
button:disabled { opacity: .56; cursor: default; }
button:enabled:hover, select:hover { background: #edf5ef; }
:focus-visible { outline: 3px solid #c36332; outline-offset: 3px; }
.player { margin: .9rem 0 1.2rem; border-radius: 16px; background: #173f38; padding: 1rem 1.4rem; color: #fff; }
#date, #time { font-variant-numeric: tabular-nums; }
#wave { width: 100%; height: 96px; margin: .75rem 0; display: block; fill: #87c7b1; }
#wave .heard { fill: #ffd496; }
#play { min-width: 9em; background: #ffdaa8; border-color: transparent; color: #243e36; }
#play:enabled:hover { background: #ffe9c9; }
#play span:first-child { margin-right: .25rem; }
fieldset { margin: 0; border: 0; padding: 0; min-width: 0; }
legend { padding: 0; font-weight: 700; font-size: 1.1rem; margin-bottom: .65rem; }
#choices { display: grid; grid-template-columns: 1fr 1fr; gap: .65rem; margin-bottom: 1.1rem; }
#choices button { display: flex; gap: .7rem; align-items: center; min-height: 52px; text-align: left; }
kbd { border-radius: .4rem; font: 600 .88rem system-ui; color: #315748; background: #e9f1ed; padding: .2rem .5rem; }
#save, #choices [aria-pressed=true] { background: #256353; color: white; border-color: #256353; }
#save:enabled:hover, #choices [aria-pressed=true]:hover { background: #18493e; }
#clear { color: #4c6259; border-color: transparent; font-size: .92rem; }
#status { min-height: 1.5em; margin-top: .6rem; color: #285f4f; font-size: .92rem; }
.foot p { margin: 0; font-size: .9rem; }
#save { flex-shrink: 0; }
details { color: #455f56; margin-top: 1.3rem; font-size: .91rem; }
summary { cursor: pointer; min-height: 44px; }
@media (min-width: 561px) and (max-height: 850px) {
  main { margin-block: .65rem; }
  h1 { margin-top: .3rem; font-size: 1.8rem; }
  p { margin-bottom: .55rem; }
  section { margin-block: .5rem .8rem; padding: .85rem 1.2rem; }
  .player { margin: .65rem 0; padding: .65rem 1rem; }
  #wave { height: 66px; margin: .45rem 0; }
  #choices { margin-bottom: .6rem; }
  #choices button { min-height: 46px; }
  #status { margin-top: .3rem; }
}
@media (max-width: 560px) {
  main { padding: 0 .7rem; margin: .7rem auto; }
  section, .player { padding: .8rem; }
  .row { gap: .3rem; }
  h1 { margin-top: .55rem; }
  #choices { gap: .45rem; }
  #choices button { justify-content: center; text-align: center; }
  button, select, #clear { font-size: .9rem; padding-inline: .45rem; }
  #play { min-width: auto; }
  #date, #time, #group { font-size: .85rem; }
  kbd { display: none; }
  #wave { height: 65px; }
  .foot { align-items: stretch; flex-direction: column; }
}
"""


_SCRIPT = """
(() => {
    const el = id => document.getElementById(id);
    const clips = JSON.parse(el('events').textContent);
    el('events').remove();
    const choices = [...document.querySelectorAll('[data-label]')];
    const names = new Map(choices.map(b => [b.dataset.label, b.lastChild.textContent]));
    const labels = new Map();
    let index = 0, player = null, changed = false;
    el('progress').max = clips.length;
    for (const clip of clips) el('clip').add(new Option(''));

    function drawTime() {
        const at = player ? player.currentTime : 0;
        const end = clips[index].seconds;
        el('time').textContent = at.toFixed(1) + ' / ' + end.toFixed(1) + ' s';
        const bars = el('wave').children;
        for (let i = 0; i < bars.length; i++) {
            bars[i].classList.toggle('heard', i < at / end * bars.length);
        }
    }

    function drawPlayer() {
        const playing = player && !player.paused;
        el('verb').textContent = playing ? 'Pause' : player && player.ended ? 'Replay' : 'Play clip';
        el('play').firstElementChild.textContent = playing ? 'Ⅱ' : '▶';
        drawTime();
    }

    async function play() {
        if (!player) {
            player = new Audio('data:audio/wav;base64,' + clips[index].wav);
            player.ontimeupdate = drawTime;
            player.onplay = player.onpause = player.onended = drawPlayer;
        }
        if (!player.paused) {
            player.pause();
            return;
        }
        const active = player;
        try {
            await active.play();
        } catch {
            if (active === player) el('status').textContent = 'Could not play this clip. You can skip it.';
        }
    }

    function show(next, message = '') {
        if (player) {
            player.ontimeupdate = player.onplay = player.onpause = player.onended = null;
            player.pause();
            player = null;
        }
        index = next;
        const clip = clips[index];
        el('group').textContent = clip.group;
        el('date').textContent = clip.day + ' · ' + clip.time;
        el('wave').replaceChildren();
        clip.bars.forEach((h, i) => {
            const bar = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
            bar.setAttribute('x', 6 * i);
            bar.setAttribute('width', 4);
            bar.setAttribute('y', (100 - h) / 2);
            bar.setAttribute('height', h);
            bar.setAttribute('rx', 2);
            el('wave').append(bar);
        });
        clips.forEach((item, i) => {
            const label = names.get(labels.get(item.at));
            el('clip').options[i].text = 'Clip ' + (i + 1) + ' of ' + clips.length + (label ? ' · ' + label : '');
        });
        el('clip').selectedIndex = index;
        el('count').textContent = labels.size + ' of ' + clips.length + ' labeled';
        el('progress').value = labels.size;
        el('save').disabled = !labels.size;
        el('previous').disabled = index === 0;
        el('next').disabled = index === clips.length - 1;
        el('next').textContent = labels.has(clip.at) ? 'Next →' : 'Skip →';
        el('clear').disabled = !labels.has(clip.at);
        for (const button of choices) {
            button.setAttribute('aria-pressed', String(labels.get(clip.at) === button.dataset.label));
        }
        const complete = labels.size === clips.length;
        el('status').textContent = message + (complete ? ' All labeled. Download your labels below.' : '');
        drawPlayer();
    }

    function mark(label) {
        const message = 'Clip ' + (index + 1) + ' · ' + names.get(label) + '.';
        labels.set(clips[index].at, label);
        changed = true;
        show(Math.min(index + 1, clips.length - 1), message);
    }

    el('play').onclick = play;
    el('previous').onclick = () => show(index - 1);
    el('next').onclick = () => show(index + 1);
    el('clip').onchange = () => show(el('clip').selectedIndex);
    for (const button of choices) button.onclick = () => mark(button.dataset.label);
    el('clear').onclick = () => {
        labels.delete(clips[index].at);
        changed = labels.size > 0;
        show(index, 'Label cleared.');
    };
    el('save').onclick = () => {
        const rows = clips.filter(c => labels.has(c.at)).map(c => ({at: c.at, label: labels.get(c.at)}));
        const output = new Blob([JSON.stringify(rows, null, 2)], {type: 'application/json'});
        const link = document.createElement('a');
        link.href = URL.createObjectURL(output);
        link.download = 'door-labels.json';
        document.body.append(link);
        link.click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(link.href), 30000);
        changed = false;
        el('status').textContent = 'Download requested. Check your downloads before closing.';
    };
    window.addEventListener('beforeunload', e => {
        if (changed) { e.preventDefault(); e.returnValue = true; }
    });
    document.addEventListener('keydown', e => {
        if (e.repeat || e.altKey || e.ctrlKey || e.metaKey || e.target === el('clip')) return;
        if (e.key === 'ArrowLeft') el('previous').click();
        else if (e.key === 'ArrowRight') el('next').click();
        else if (e.key.toLowerCase() === 'p') play();
        else if (/^[1-4]$/.test(e.key)) choices[Number(e.key) - 1].click();
        else return;
        e.preventDefault();
    });
    show(0);
})();
"""
