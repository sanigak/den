// DOC: home_overview#freshness
(() => {
    const root = document.querySelector('[data-overview-url]');
    const groups = root.querySelectorAll('[data-group]');
    const live = document.getElementById('ho-live');
    const history = document.getElementById('ho-history');
    const clock = document.getElementById('ho-clock');
    const error = document.getElementById('ho-error');
    const previous = new WeakMap();
    let pending;
    let expiry;
    let next;

    function text(tag, value, className) {
        if (typeof value !== 'string') throw new Error();
        const node = document.createElement(tag);
        if (className) node.className = className;
        node.textContent = value;
        return node;
    }

    function rows(panel, values) {
        if (!Array.isArray(values)) throw new Error();
        const key = JSON.stringify(values);
        if (previous.get(panel) === key) return;
        const list = values.map(row => {
            const item = document.createElement('li');
            const value = text('span', row.value, 'ho-tag');
            value.dataset.tone = row.tone;
            item.append(text('strong', row.name), value, text('small', row.note));
            if (row.facts.length) {
                const facts = text('div', '', 'ho-facts');
                for (const fact of row.facts) facts.append(text('span', fact));
                item.append(facts);
            }
            return item;
        });
        panel.querySelector('.ho-rows').replaceChildren(...list);
        panel.querySelector('.ho-empty').hidden = list.length > 0;
        previous.set(panel, key);
    }

    function unavailable() {
        clearTimeout(expiry);
        root.classList.remove('ho-pending');
        live.hidden = history.hidden = true;
        clock.textContent = 'Waiting for Den';
        error.textContent = 'Readings unavailable. Den will check again while this page is open.';
        error.hidden = false;
    }

    function waitForReading() {
        clearTimeout(expiry);
        root.classList.add('ho-pending');
        clock.textContent = 'Checking Den…';
    }

    function display(data, elapsed) {
        const remaining = data.expires_ms - elapsed;
        const estimate = data.estimate;
        if (!Number.isFinite(data.expires_ms) || remaining <= 0 || remaining > 10000 ||
            ![estimate.label, estimate.confidence, estimate.latest, data.as_of].every(v => typeof v === 'string' && v))
            throw new Error();
        document.getElementById('ho-estimate').textContent = estimate.label;
        document.getElementById('ho-confidence').textContent = estimate.confidence;
        document.getElementById('ho-age').textContent = estimate.latest;
        document.getElementById('ho-reasons').replaceChildren(...estimate.reasons.map(reason => text('li', reason)));
        for (const group of groups) rows(group, data.groups[group.dataset.group]);
        rows(history, data.timeline.entries);
        document.getElementById('ho-older').hidden = !data.timeline.more;
        clock.textContent = 'Updated ' + data.as_of;
        error.hidden = true;
        live.hidden = history.hidden = false;
        root.classList.remove('ho-pending');
        clearTimeout(expiry);
        expiry = setTimeout(waitForReading, remaining);
        return remaining;
    }

    async function refresh() {
        if (pending || document.hidden) return;
        const request = new AbortController();
        const start = performance.now();
        pending = request;
        const timeout = setTimeout(() => request.abort(), 4000);
        let delay = 5000;
        try {
            const response = await fetch(root.dataset.overviewUrl, {
                mode: 'same-origin', credentials: 'same-origin', redirect: 'error', cache: 'no-store',
                signal: request.signal,
            });
            if (!response.ok) throw new Error();
            const data = await response.json();
            if (pending !== request || document.hidden || request.signal.aborted) return;
            const remaining = display(data, performance.now() - start);
            delay = Math.min(delay, Math.ceil(remaining));
        } catch {
            if (pending === request) unavailable();
        } finally {
            clearTimeout(timeout);
            if (pending === request) {
                pending = null;
                next = setTimeout(refresh, delay);
            }
        }
    }

    function pause() {
        clearTimeout(next);
        pending?.abort();
        pending = null;
        waitForReading();
    }

    document.addEventListener('visibilitychange', () => document.hidden ? pause() : refresh());
    window.addEventListener('pagehide', pause);
    window.addEventListener('pageshow', event => { if (event.persisted) refresh(); });
    window.addEventListener('offline', () => { pause(); unavailable(); });
    window.addEventListener('online', () => { clearTimeout(next); refresh(); });
    waitForReading();
    refresh();
})();
