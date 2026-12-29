// DOC: home_control#controls
for (const field of document.querySelectorAll('.hc-bulb input[type="range"]')) {
    field.addEventListener('input', () => {
        field.form.querySelector('output').value = field.value + '%';
    });
}
for (const form of document.querySelectorAll('[data-confirm-home]')) {
    form.addEventListener('submit', event => {
        if (!window.confirm(form.dataset.confirmHome)) event.preventDefault();
    });
}
const routine = document.querySelector('[data-rule]');
if (routine) {
    const trigger = routine.elements.trigger;
    const door = routine.elements.door;
    const mode = routine.elements.mode;
    function showConditions() {
        const paired = trigger.value.startsWith('arrival:');
        routine.querySelector('[data-door]').hidden = !paired;
        routine.querySelector('[data-end]').hidden = trigger.value === 'clock';
        const sound = paired && door.value.startsWith('sound@');
        routine.querySelector('[data-sound-note]').hidden = !sound;
        if (sound && mode.value === 'run') mode.value = 'observe';
        mode.querySelector('option[value="run"]').disabled = sound;
    }
    trigger.addEventListener('change', showConditions);
    door.addEventListener('change', showConditions);
    showConditions();
}

// DOC: phone_arrivals#setup
for (const button of document.querySelectorAll('[data-copy]')) {
    const original = button.textContent;
    const field = button.closest('.hc-copy').querySelector('input, textarea');
    button.addEventListener('click', async () => {
        try {
            await navigator.clipboard.writeText(field.value);
            button.textContent = 'Copied';
        } catch {
            field.focus();
            field.select();
            button.textContent = 'Select & copy';
        }
        setTimeout(() => { button.textContent = original; }, 2500);
    });
}
const phoneTest = document.querySelector('[data-phone-test]');
if (phoneTest) {
    const button = phoneTest.querySelector('button');
    const status = phoneTest.querySelector('[role=status]');
    button.addEventListener('click', async () => {
        button.disabled = true;
        status.textContent = 'Checking this phone…';
        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(), 10000);
        try {
            const response = await fetch(phoneTest.action, {
                method: 'POST', mode: 'same-origin', credentials: 'same-origin', redirect: 'error',
                headers: { 'X-CSRFToken': phoneTest.elements.csrfmiddlewaretoken.value },
                signal: controller.signal,
            });
            const data = await response.json();
            if (!response.ok || !data.ok || data.report !== 'test' || data.changed !== false) throw new Error();
            status.textContent = 'Connected to Den. Your status is unchanged.';
        } catch {
            status.textContent = 'Check Tailscale and enrollment, then refresh this page and try again.';
        } finally {
            clearTimeout(timer);
            button.disabled = false;
        }
    });
}

// DOC: home_control#room-activity
const roomCards = document.querySelectorAll('[data-room-listener]');
if (roomCards.length) {
    const url = document.querySelector('[data-room-url]').dataset.roomUrl;
    const visible = new Set();
    const expiry = new WeakMap();
    let poll;
    let pending;

    function clearReading(card) {
        clearTimeout(expiry.get(card));
        card.querySelector('[data-room-state]').textContent = 'No recent reading';
        card.querySelector('[data-room-time]').textContent = '';
    }

    function renderReading(card, data, elapsed) {
        const { roomListener, cameraScope } = card.dataset;
        const { now } = data;
        const reading = cameraScope ? data.cameras?.[roomListener]?.[cameraScope] : data.readings?.[roomListener];
        if (!reading || typeof reading.time !== 'string' || !reading.time ||
            !Number.isFinite(now) || !Number.isFinite(reading.seen) || reading.seen > now) return clearReading(card);
        const label = cameraScope ? reading.label : {active: 'Recent room activity', quiet: 'No recent activity'}[reading.status];
        const remaining = 30000 - (now - reading.seen) * 1000 - elapsed;
        if (remaining <= 0 || typeof label !== 'string' || !label) return clearReading(card);
        clearTimeout(expiry.get(card));
        card.querySelector('[data-room-state]').textContent = label;
        card.querySelector('[data-room-time]').textContent = ' · ' + reading.time;
        expiry.set(card, setTimeout(() => clearReading(card), remaining));
    }

    async function refreshRooms() {
        if (pending || document.hidden || !visible.size) return;
        const start = performance.now();
        const request = new AbortController();
        pending = request;
        const timeout = setTimeout(() => request.abort(), 4000);
        try {
            const response = await fetch(url, {
                mode: 'same-origin', credentials: 'same-origin', redirect: 'error', cache: 'no-store',
                signal: request.signal,
            });
            if (!response.ok) throw new Error();
            const data = await response.json();
            if (pending !== request || document.hidden) return;
            for (const card of visible) {
                renderReading(card, data, performance.now() - start);
            }
        } catch {
            if (pending === request) visible.forEach(clearReading);
        } finally {
            clearTimeout(timeout);
            if (pending === request) pending = null;
        }
    }

    function pauseRooms() {
        clearInterval(poll);
        poll = null;
        pending?.abort();
        pending = null;
        visible.forEach(clearReading);
    }

    function syncRooms() {
        if (document.hidden || !visible.size) return pauseRooms();
        if (!poll) {
            refreshRooms();
            poll = setInterval(refreshRooms, 5000);
        }
    }

    const roomObserver = new IntersectionObserver(entries => {
        for (const entry of entries) {
            if (entry.isIntersecting) visible.add(entry.target);
            else {
                visible.delete(entry.target);
                clearReading(entry.target);
            }
        }
        syncRooms();
    });
    roomCards.forEach(card => {
        clearReading(card);
        roomObserver.observe(card);
    });
    window.addEventListener('offline', () => visible.forEach(clearReading));
    document.addEventListener('visibilitychange', syncRooms);
    window.addEventListener('pagehide', pauseRooms);
    window.addEventListener('pageshow', syncRooms);
}
