// DOC: home_lighting#controls
(() => {
    const desk = document.getElementById('lighting');
    if (!desk) return;
    const byId = id => document.getElementById('ld-' + id);
    const all = selector => [...desk.querySelectorAll(selector)];
    const pressed = (button, value) => button.setAttribute('aria-pressed', String(value));
    const lamp = byId('lamp'), level = byId('level'), feedback = byId('feedback');
    const tones = all('[data-tone]'), groups = all('[data-target]');
    const toneNames = new Map(tones.map(b => [b.dataset.tone, b.childNodes[1].textContent.trim()]));
    const sequence = ['#ff1729', '5000', '#2546ff'];
    const command = type => desk.querySelector('[data-command-type="' + type + '"]');
    const customOption = new Option('Custom', '');
    const save = byId('save');
    const titles = {
        queued: 'Queued', sending: 'Sending', sent: 'Sent', simulated: 'Practice only',
        busy: 'Busy, try later', cancelled: 'Stopped', expired: 'Expired',
        partial: 'Incomplete, check the lamps', failed: 'Failed, check the lamps',
        unknown: 'Check the lamps before trying again',
    };
    let target, name, count, keys, mode = 'colors', kind = 'breathe';
    let rgb = '#ff9e19', kelvin = '2700';
    let animation = 0, timer, previewing = false;
    let pending, active = false, posting = false, refreshTimer, lastPoll = 0;

    function note(text, problem = false) {
        feedback.textContent = text;
        feedback.classList.toggle('problem', problem);
    }

    function tint(tone) {
        if (String(tone).startsWith('#')) return tone;
        const whites = tones.filter(b => b.dataset.tint);
        return whites.reduce((a, b) => Math.abs(b.dataset.tone - tone) < Math.abs(a.dataset.tone - tone)
            ? b : a).dataset.tint;
    }

    function paint(looks, fade = 300) {
        [...byId('glow').children].forEach((lamp, i) => {
            const [color, brightness] = looks[i % looks.length];
            lamp.style.transition = 'color ' + fade + 'ms linear, opacity ' + fade + 'ms linear';
            lamp.style.color = tint(color);
            lamp.style.opacity = String(0.1 + brightness * .009);
        });
    }

    function tone() {
        if (mode === 'whites') return kelvin;
        if (mode === 'effects') return byId('tone').value;
        return rgb;
    }

    function second() {
        return count > 1 && mode === 'colors' ? byId('second').value : '';
    }

    function update() {
        clearTimeout(timer);
        animation++;
        previewing = false;
        byId('end-preview').hidden = true;
        byId('watch').textContent = 'Preview here';
        byId('preview-label').textContent = 'Preview';
        const color = tone();
        byId('value').textContent = level.value + '%';
        for (const b of tones) pressed(b, b.dataset.tone === color);
        command('level').textContent = 'Turn on · ' + level.value + '%';
        const pair = second();
        byId('pair').hidden = count < 2;
        byId('pair-note').hidden = !pair;
        if (pair) {
            const names = keys.map(key => [...lamp.options].find(o => o.value === 'bulb-' + key).dataset.name);
            byId('pair-note').textContent = count === 2
                ? names[0] + ' · ' + (toneNames.get(color) || color) + ' / ' + names[1] + ' · ' + toneNames.get(pair)
                : 'Colors alternate across the selected lights.';
        }
        command('color').disabled = posting;
        command('color').textContent = pair ? 'Apply pair' : 'Apply ' + (toneNames.get(color) || (color.startsWith('#') ? color : color + ' K'));
        if (save) save.href = save.dataset.editor + '?' + new URLSearchParams({target, level: level.value, color, second: pair});
        const sample = {
            aurora: ['#3ee4a7', '#00c7bc', '#4ccaff', '#2546ff', '#823bff', '#2546ff'],
            flag: ['#ff1729'], volley: ['#ff368a', '#2546ff'], embers: [2000, '#ff9e19'],
            custom: sequence.length ? sequence : ['2700'],
        };
        const colors = mode === 'effects' && sample[kind] ? sample[kind] : pair ? [color, pair] : [color];
        paint(colors.map(c => [c, level.value]));
        const invalid = kind === 'custom' && sequence.length < 2;
        byId('watch').disabled = invalid || count > 8;
        byId('play').disabled = invalid || count > 8 || active || posting;
        byId('play').textContent = 'Play on ' + name;
        byId('description').textContent = count > 8 ? 'Choose up to eight lights for effects.'
            : all('[data-kind]').find(b => b.dataset.kind === kind).dataset.info;
    }

    function select(group) {
        for (const b of groups) pressed(b, group === b);
        if (group) lamp.value = '';
        lamp.classList.toggle('is-bulb', !group);
        target = group ? group.dataset.target : lamp.value;
        name = group ? group.textContent.trim() : lamp.selectedOptions[0].dataset.name;
        keys = group ? group.dataset.keys.split(',') : [target.slice(5)];
        count = keys.length;
        byId('name').textContent = name;
        byId('count').textContent = count + (count === 1 ? ' light' : ' lights');
        byId('glow').replaceChildren(...Array.from({length: Math.min(count, 8)}, () => document.createElement('i')));
        update();
    }

    function setEffect(button) {
        kind = button.dataset.kind;
        for (const b of all('[data-kind]')) pressed(b, b === button);
        byId('effect-tone').hidden = !['breathe', 'chase', 'flash'].includes(kind);
        byId('warning').hidden = kind !== 'flash';
        byId('timing').hidden = kind === 'flash';
        byId('transition').hidden = byId('pattern').hidden = kind !== 'custom';
        update();
    }

    function renderSequence() {
        byId('sequence').replaceChildren(...sequence.map(color => {
            const tile = document.createElement('i');
            tile.style.backgroundColor = tint(color);
            return tile;
        }));
        byId('order').textContent = (sequence.map(c => c === '5000' ? 'White' : toneNames.get(c)).join(' → ')
            || 'Pick at least two colors') + ' · ' + sequence.length + '/6';
        for (const button of all('[data-pick]')) button.disabled = sequence.length >= 6;
        byId('undo').disabled = byId('clear').disabled = !sequence.length;
        update();
    }

    function parameters() {
        const params = new URLSearchParams({target, color: tone(), second: second(), level: level.value, kind,
            speed: byId('speed').value, blend: byId('blend').value});
        if (kind === 'custom') sequence.forEach(c => params.append('sequence', c));
        return params;
    }

    async function json(url, params) {
        const controller = new AbortController();
        const timeout = setTimeout(() => controller.abort(), 9000);
        try {
            const options = {mode: 'same-origin', redirect: 'error', signal: controller.signal, cache: 'no-store'};
            if (params) {
                options.method = 'POST';
                options.body = params;
                options.headers = {'X-CSRFToken': desk.querySelector('[name=csrfmiddlewaretoken]').value};
            }
            const response = await fetch(url, options);
            if (!response.ok) {
                if ([400, 429].includes(response.status)) throw new Error((await response.text()).slice(0, 160));
                throw new Error('Could not reach Den. Refresh the page before trying again.');
            }
            return await response.json();
        } finally {
            clearTimeout(timeout);
        }
    }

    async function preview() {
        if (previewing) { update(); return; }
        previewing = true;
        const id = ++animation;
        byId('end-preview').hidden = false;
        byId('watch').textContent = 'Stop preview';
        try {
            const {frames} = await json(desk.dataset.preview + '?' + parameters());
            function step(index) {
                if (id !== animation) return;
                if (index >= frames.length) { update(); return; }
                const [hold, fade, looks] = frames[index];
                paint(looks, fade);
                byId('preview-label').textContent = 'Preview · ' + (index + 1) + '/' + frames.length;
                timer = setTimeout(() => step(index + 1), hold);
            }
            if (id === animation && byId('glow').getBoundingClientRect().top < 60) {
                byId('glow').scrollIntoView({block: 'center'});
            }
            step(0);
        } catch (error) {
            if (id === animation) { update(); note(error.message, true); }
        }
    }

    function receipt(detail, status, effect) {
        let title = titles[status] || titles.unknown;
        if (effect && status === 'sending') title = 'Playing';
        if (effect && status === 'sent') title = 'Finished · restore sent';
        note(title + ' · ' + detail, ['busy', 'failed', 'partial', 'expired', 'unknown'].includes(status));
    }

    function running(detail, stopping) {
        active = Boolean(detail);
        byId('running').hidden = !active;
        byId('now').textContent = (stopping ? 'Stopping · ' : 'Effect · ') + detail;
        byId('stop').disabled = stopping;
        byId('play').disabled = active || posting || byId('watch').disabled;
    }

    function schedule(delay) {
        clearTimeout(refreshTimer);
        refreshTimer = setTimeout(poll, delay);
    }

    async function poll() {
        if (document.hidden) return;
        const id = ++lastPoll;
        const query = pending ? '?id=' + pending.id : '';
        let delay = 6000;
        try {
            const result = await json(desk.dataset.status + query);
            if (id !== lastPoll) return;
            running(result.active, result.stopping);
            if (pending) {
                receipt(pending.detail, result.status, pending.effect);
                if (!['queued', 'sending'].includes(result.status)) {
                    pending = null;
                    delay = 1600;
                }
            }
            for (const row of document.querySelectorAll('.hc-bulb[data-bulb]')) {
                const bulb = result.lights[row.dataset.bulb];
                if (!bulb) continue;
                row.querySelector('.hc-dot').classList.toggle('lit', bulb.on && !bulb.stale);
                row.querySelector('small').textContent = bulb.stale ? 'Unknown' : bulb.on
                    ? 'On' + (bulb.brightness ? ' · ' + bulb.brightness + '%' : '') : 'Off';
                const slider = row.querySelector('input[type=range]');
                if (bulb.brightness && !slider.dataset.edited && slider !== document.activeElement) {
                    slider.value = bulb.brightness;
                    row.querySelector('output').value = bulb.brightness + '%';
                }
            }
        } catch {
            if (id === lastPoll && (active || pending)) note('Connection lost. Check the lamps before trying again.', true);
        } finally {
            if (id === lastPoll) schedule(pending || active ? 1000 : delay);
        }
    }

    async function send(action) {
        if (posting) return;
        if (action === 'effect') {
            const warning = kind === 'flash' ? 'This flashes twice. ' : '';
            if (!window.confirm(warning + 'Play ' + all('[data-kind]').find(b => b.dataset.kind === kind).textContent
                + ' on ' + name + '? This can turn on lights that are off.')) return;
        }
        update();
        const params = parameters();
        params.set('action', action);
        if (action === 'effect') params.set('confirm', 'play');
        posting = true;
        for (const b of all('[data-command-type], #ld-stop')) b.disabled = true;
        lastPoll++;
        byId('play').disabled = true;
        note('Sending…');
        try {
            const data = await json(desk.dataset.command, params);
            if (action === 'stop') {
                note('Stop requested. Restoring the previous settings.');
            } else {
                receipt(data.detail, data.status, action === 'effect');
                pending = data.status === 'queued' ? {...data, effect: action === 'effect'} : null;
                if (pending && pending.effect) running(data.detail, false);
            }
        } catch (error) {
            note(error.message + ' Check the lamps before trying again.', true);
        } finally {
            posting = false;
            for (const b of all('[data-command-type], #ld-stop')) b.disabled = false;
            byId('play').disabled = active || byId('watch').disabled;
            schedule(300);
        }
    }

    for (const b of groups) b.onclick = () => select(b);
    lamp.onchange = () => select(lamp.value ? null : groups[0]);
    level.oninput = update;
    byId('second').onchange = update;
    for (const b of all('[data-mode]')) b.onclick = () => {
        if (b.dataset.mode === 'effects' && mode !== 'effects') {
            const value = tone();
            if (!toneNames.has(value)) {
                customOption.value = value;
                byId('tone').add(customOption);
            }
            byId('tone').value = value;
        }
        mode = b.dataset.mode;
        for (const button of all('[data-mode]')) pressed(button, b === button);
        for (const panel of all('[data-panel]')) panel.hidden = panel.dataset.panel !== mode;
        byId('static').hidden = mode === 'effects';
        update();
    };
    for (const b of tones) {
        b.querySelector('i').style.backgroundColor = tint(b.dataset.tone);
        b.onclick = () => {
            if (mode === 'colors') byId('hex').value = rgb = b.dataset.tone;
            else byId('kelvin').value = kelvin = b.dataset.tone;
            update();
        };
    }
    byId('use').onclick = () => {
        const raw = byId('hex').value.toLowerCase().replace(/^#/, '');
        if (!/^[0-9a-f]{6}$/.test(raw) || raw === '000000') return note('Enter six hex digits. Use Off for black.', true);
        rgb = '#' + raw;
        update();
    };
    byId('kelvin').oninput = () => {
        const input = byId('kelvin');
        command('color').disabled = posting || !input.value || !input.validity.valid;
        if (!command('color').disabled) { kelvin = input.value; update(); }
    };
    byId('kelvin').onchange = () => { byId('kelvin').value = kelvin; update(); };
    for (const b of all('[data-kind]')) b.onclick = () => setEffect(b);
    for (const b of all('[data-pick]')) {
        b.querySelector('i').style.backgroundColor = tint(b.dataset.pick);
        b.onclick = () => { if (sequence.length < 6) sequence.push(b.dataset.pick); renderSequence(); };
    }
    byId('undo').onclick = () => { sequence.pop(); renderSequence(); };
    byId('clear').onclick = () => { sequence.length = 0; renderSequence(); };
    for (const id of ['tone', 'speed', 'blend']) byId(id).onchange = update;
    for (const b of all('[data-command-type]')) b.onclick = () => send(b.dataset.commandType);
    byId('watch').onclick = preview;
    byId('end-preview').onclick = update;
    byId('play').onclick = () => send('effect');
    byId('stop').onclick = () => send('stop');
    for (const input of document.querySelectorAll('.hc-bulb input[type=range]')) {
        input.addEventListener('input', () => { input.dataset.edited = '1'; });
    }
    document.addEventListener('visibilitychange', () => {
        if (!document.hidden) poll();
        else if (previewing) update();
    });
    select(groups[0]);
    setEffect(all('[data-kind]')[0]);
    renderSequence();
    desk.hidden = false;
    poll();
})();
