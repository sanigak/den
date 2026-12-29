// DOC: workouts#logging
(() => {
    let panel = document.getElementById('gym-active');
    if (!panel) return;
    let pending = false;
    let deadline = 0;
    const now = () => Math.floor(Date.now() / 1000);
    const display = seconds => Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0');
    const timerKey = () => 'den-rest-' + panel.dataset.workout;

    function tick() {
        const rest = Math.max(0, deadline - now());
        panel.querySelector('#elapsed').textContent = display(Math.max(0, now() - Number(panel.dataset.start)));
        panel.querySelector('.gym-rest').hidden = !rest;
        panel.querySelector('#remaining').textContent = display(rest);
    }

    function rememberRest() {
        try {
            sessionStorage.setItem(timerKey(), JSON.stringify({original: panel.dataset.rest, deadline}));
        } catch {
            // The timer also works without session storage.
        }
        tick();
    }

    function showGoals() {
        const goals = panel.querySelector('[data-bests]');
        const weight = panel.querySelector('#lb');
        if (!goals || !weight) return;
        const lb = weight.valueAsNumber;
        goals.hidden = !weight.validity.valid || !Number.isFinite(lb);
        if (goals.hidden) return;
        const best = JSON.parse(goals.dataset.bests)[lb];
        const loads = JSON.parse(goals.dataset.loads);
        const required = loads.findIndex(minimum => lb >= minimum) + 1;
        const reps = n => n + (n === 1 ? ' rep' : ' reps');
        const limit = Number(panel.querySelector('#reps').max);
        let repTarget = 'First set';
        if (best) repTarget = best < limit ? reps(best + 1) : 'At limit';
        goals.querySelector('#rep-goal').textContent = repTarget;
        goals.querySelector('#rep-best').textContent = best ? 'Best · ' + reps(best) : 'New at ' + lb + ' lb';
        let maxTarget = 'First estimate';
        if (loads.length) maxTarget = required ? reps(required) : 'Out of range';
        goals.querySelector('#max-goal').textContent = lb ? maxTarget : 'No estimate';
        const caption = goals.querySelector('#max-best');
        caption.textContent = !lb ? 'Zero load' : required ? caption.dataset.best : '1–15 reps only';
    }

    function celebrate() {
        const award = panel.querySelector('.gym-earned');
        if (!award || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
        award.classList.add('gym-celebrate');
        if (typeof navigator.vibrate === 'function') {
            try {
                navigator.vibrate(award.classList.contains('gym-earned-gold') ? [35, 55, 65] : 30);
            } catch {
                // Haptics are optional.
            }
        }
    }

    function showLogCount() {
        const button = panel.querySelector('button[value="log"]');
        if (!button) return;
        const field = panel.querySelector('#reps');
        const label = button.dataset.label ||= button.textContent.trim();
        const count = Number(field.value || field.placeholder);
        button.textContent = field.validity.valid ? label + ' · ' + count + (count === 1 ? ' rep' : ' reps') : label;
    }

    // DOC: responsive_layout#fitness
    const viewport = window.visualViewport;
    let layoutTimer;
    function keepSetVisible() {
        window.clearTimeout(layoutTimer);
        layoutTimer = window.setTimeout(() => {
            const field = document.activeElement;
            const editing = panel.contains(field) && field.matches('.gym-now input') &&
                window.matchMedia('(max-width: 991.98px)').matches;
            const height = viewport?.height ?? window.innerHeight;
            const keyboard = editing && window.innerHeight - height > 100;
            if (!keyboard) panel.style.removeProperty('padding-bottom');
            if (!editing) return;
            const button = field.form.querySelector('.gym-button');
            const top = viewport?.offsetTop ?? 0;
            // Leave room for the iOS keyboard toolbar when it overlays the page.
            const gap = keyboard ? 64 : 16;
            const overflow = button.getBoundingClientRect().bottom + gap - (top + height);
            const nav = document.querySelector('.sticky-top')?.getBoundingClientRect().bottom ?? 0;
            const room = field.getBoundingClientRect().top - Math.max(top, nav) - 8;
            const shift = Math.min(Math.ceil(overflow), room);
            if (shift <= 0) return;
            // A collapsed lift list can leave too little page below the active row.
            const available = document.documentElement.scrollHeight - window.innerHeight - window.scrollY;
            if (keyboard && shift > available) {
                const padding = parseFloat(panel.style.paddingBottom) || 0;
                panel.style.paddingBottom = Math.ceil(padding + shift - available) + 'px';
            }
            window.scrollBy(0, shift);
        }, 120);
    }

    function refreshPanel() {
        showLogCount();
        showGoals();
        deadline = Math.floor(Number(panel.dataset.rest) / 1000);
        try {
            const saved = JSON.parse(sessionStorage.getItem(timerKey()));
            if (saved?.original === panel.dataset.rest) deadline = saved.deadline;
        } catch {
            // Use the set timestamp instead.
        }
        tick();
    }

    refreshPanel();
    window.setInterval(tick, 1000);
    document.addEventListener('visibilitychange', tick);
    document.addEventListener('focusin', keepSetVisible);
    (viewport || window).addEventListener('resize', keepSetVisible);
    document.addEventListener('input', event => {
        if (event.target.id === 'lb') showGoals();
        if (event.target.id === 'reps') showLogCount();
    });
    document.addEventListener('click', event => {
        const button = event.target.closest('button');
        if (!button || !panel.contains(button)) return;
        if (button.id === 'end-rest' || button.id === 'more-time') {
            deadline = button.id === 'end-rest' ? 0 : deadline + 30;
            rememberRest();
        }
    });

    function warn(message) {
        const alert = panel.querySelector('#gym-alert');
        alert.textContent = message + ' ';
        const reload = document.createElement('a');
        reload.href = location.pathname;
        reload.textContent = 'Reload workout';
        alert.append(reload);
        alert.hidden = false;
        alert.scrollIntoView({block: 'center'});
    }

    document.addEventListener('submit', async event => {
        const form = event.target;
        if (event.defaultPrevented || !panel.contains(form)) return;
        if (pending) {
            event.preventDefault();
            return;
        }
        if (!form.hasAttribute('data-ajax') || !event.submitter) return;
        event.preventDefault();
        pending = true;
        const button = event.submitter;
        const body = new FormData(form);
        body.set(button.name, button.value);
        const label = button.textContent;
        button.textContent = 'Saving…';
        panel.setAttribute('aria-busy', 'true');
        panel.querySelectorAll('button, input, select').forEach(control => { control.disabled = true; });
        const controller = new AbortController();
        const timeout = window.setTimeout(() => controller.abort(), 15000);
        try {
            const response = await fetch(form.getAttribute('action'), {
                method: 'POST', body, signal: controller.signal
            });
            if (!response.ok) {
                const reasons = {
                    400: 'Check the weight, reps or exercise and retry.',
                    403: 'Den could not verify this request. Check Tailscale and reload.',
                    409: 'This workout has changed. Reload to check the saved sets.',
                    429: 'Den is busy. Wait a minute and retry.'
                };
                warn(reasons[response.status] || 'Save unconfirmed. Check your connection and retry.');
                return;
            }
            const page = new DOMParser().parseFromString(await response.text(), 'text/html');
            const next = page.getElementById('gym-active');
            if (next?.dataset.workout !== panel.dataset.workout) {
                warn('The workout is no longer active.');
                return;
            }
            if (panel.querySelector('.gym-queue[open]')) next.querySelector('.gym-queue').open = true;
            panel.replaceWith(next);
            panel = next;
            window.history.replaceState(null, '', response.url);
            refreshPanel();
            panel.querySelector('.gym-log h2').focus({preventScroll: true});
            window.scrollTo(0, 0);
            if (button.value === 'log') celebrate();
        } catch {
            warn('Save unconfirmed. Keep this tab open, reconnect and retry.');
        } finally {
            window.clearTimeout(timeout);
            pending = false;
            panel.removeAttribute('aria-busy');
            panel.querySelectorAll('button, input, select').forEach(control => { control.disabled = false; });
            button.textContent = label;
        }
    });
})();
