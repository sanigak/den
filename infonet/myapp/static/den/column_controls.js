// DOC: household_projects#table-controls
'use strict';
function setupColumnTable(table) {
    const headers = [...table.tHead.rows[0].cells].filter(header => header.hasAttribute('data-column'));
    const noun = table.dataset.columnTable;
    const rows = new Map([...table.tBodies[0].rows].map(row => {
        const values = headers.map((header, index) => {
            const cell = row.cells[index];
            const label = cell.dataset.label ?? (cell.querySelector('a') || cell).textContent.trim();
            const value = cell.dataset.value ?? label;
            const options = [...cell.querySelectorAll('[data-option]')].map(option => option.textContent.trim());
            return {label, value, options, sortValue: cell.dataset.sortValue ?? value};
        });
        return [row, values];
    }));

    function columnOptions(index) {
        const options = new Map();
        for (const values of rows.values()) {
            const cell = values[index];
            if (!cell.options.length) options.set(cell.value, cell);
            for (const value of cell.options) options.set(value, {value, label: value, sortValue: value});
        }
        return options;
    }
    const filters = new Map();
    const collator = new Intl.Collator(undefined, {numeric: true, sensitivity: 'base'});
    const clear = document.querySelector('[data-clear-filters]');
    const status = document.querySelector('[data-table-status]');
    const searchRows = document.querySelector('[data-table-search]');
    const quickFilters = headers.map(header => document.querySelector('[data-quick-filter="' + header.dataset.column + '"]'));

    function compare(index, first, second, direction = 1) {
        if (first === second) return 0;
        if (first === '') return 1;
        if (second === '') return -1;
        const column = headers[index].dataset.column;
        const numeric = ['urgency', 'estimated_days', 'comment_count', 'created_at', 'frequency'].includes(column)
            || (column === 'category' && /^\d+$/.test(first) && /^\d+$/.test(second));
        return direction * (numeric ? Number(first) - Number(second) : collator.compare(first, second));
    }

    function applyFilters() {
        let visible = 0;
        const active = [...filters];
        const term = searchRows?.value.trim().toLocaleLowerCase() || '';
        for (const [row, values] of rows) {
            const matchesColumns = active.every(([index, selected]) => {
                const cell = values[index];
                return cell.options.length ? cell.options.some(option => selected.has(option)) : selected.has(cell.value);
            });
            row.hidden = !matchesColumns || (term && !values.some(cell =>
                [cell.label, ...cell.options].some(value => value.toLocaleLowerCase().includes(term))));
            if (!row.hidden) visible++;
        }
        headers.forEach((header, index) => {
            const button = header.querySelector('.column-filter');
            button.classList.toggle('is-filtered', filters.has(index));
            const quick = quickFilters[index];
            if (quick) {
                const selected = filters.get(index);
                quick.classList.toggle('is-filtered', Boolean(selected));
                quick.querySelector('span').textContent = selected ? '(' + selected.size + ')' : '▾';
                quick.setAttribute('aria-label', selected ? header.querySelector('.column-sort').textContent
                    + ', filtered: ' + [...selected].join(', ') : header.querySelector('.column-sort').textContent);
            }
            button.setAttribute('aria-label', 'Filter ' + header.querySelector('.column-sort').textContent
                + (filters.has(index) ? ' (active)' : ''));
        });
        clear.hidden = filters.size === 0 && !term;
        status.textContent = visible ? `Showing ${visible} of ${rows.size} ${noun}.` : `No ${noun} match these filters.`;
    }

    table.addEventListener('row-removed', event => {
        rows.delete(event.detail);
        applyFilters();
    });

    searchRows?.addEventListener('input', applyFilters);
    clear.addEventListener('click', () => {
        filters.clear();
        if (searchRows) searchRows.value = '';
        applyFilters();
        headers[0].querySelector('.column-filter').focus();
    });

    // DOC: responsive_layout#table-filters
    const nativePopover = typeof HTMLElement.prototype.showPopover === 'function';
    let fallback = null;
    function dismissFallback() {
        fallback.menu.classList.remove('is-open');
        fallback.trigger.setAttribute('aria-expanded', 'false');
        fallback = null;
    }
    if (!nativePopover) {
        document.addEventListener('pointerdown', event => {
            if (fallback && !fallback.menu.contains(event.target) && !fallback.trigger.contains(event.target)) {
                dismissFallback();
            }
        });
    }
    document.addEventListener('keydown', event => {
        if (event.key !== 'Escape') return;
        const menu = nativePopover && table.querySelector('.column-menu:popover-open');
        if (fallback) {
            event.preventDefault();
            const button = fallback.trigger;
            dismissFallback();
            button.focus();
        } else if (menu) {
            event.preventDefault();
            menu.hidePopover();
        }
    });

    headers.forEach((header, index) => {
        header.querySelector('.column-sort').addEventListener('click', () => {
            const descending = header.getAttribute('aria-sort') === 'ascending';
            headers.forEach(th => th.removeAttribute('aria-sort'));
            header.setAttribute('aria-sort', descending ? 'descending' : 'ascending');
            const sorted = [...rows].sort(([, a], [, b]) =>
                compare(index, a[index].sortValue, b[index].sortValue, descending ? -1 : 1));
            table.tBodies[0].replaceChildren(...sorted.map(([row]) => row));
        });

        const menu = header.querySelector('.column-menu');
        const columnTrigger = header.querySelector('.column-filter');
        let trigger = columnTrigger;
        const search = menu.querySelector('input[type=search]');
        const all = menu.querySelector('.select-all');
        const list = menu.querySelector('.filter-options');
        let choices = [];
        let options;

        function syncSelectAll() {
            const visible = choices.filter(box => !box.parentElement.hidden);
            const checked = visible.filter(box => box.checked).length;
            all.checked = visible.length > 0 && checked === visible.length;
            all.indeterminate = checked > 0 && checked < visible.length;
            all.disabled = visible.length === 0;
        }

        function prepareMenu(button) {
            trigger = button;
            search.value = '';
            options = columnOptions(index);
            const entries = [...options.values()].sort((a, b) => compare(index, a.sortValue, b.sortValue));
            choices = entries.map(({value, label}) => {
                const box = document.createElement('input');
                box.type = 'checkbox';
                box.value = value;
                box.checked = filters.get(index)?.has(value) ?? true;
                const option = document.createElement('label');
                option.append(box, document.createTextNode(label));
                return box;
            });
            list.replaceChildren(...choices.map(box => box.parentElement));
            syncSelectAll();
        }
        function positionMenu() {
            if (nativePopover ? !menu.matches(':popover-open') : fallback?.menu !== menu) return;
            const rect = trigger.getBoundingClientRect();
            const x = Math.max(8, Math.min(rect.left, document.documentElement.clientWidth - menu.offsetWidth - 8));
            const y = rect.bottom + menu.offsetHeight + 8 <= window.innerHeight ? rect.bottom : rect.top - menu.offsetHeight;
            menu.style.left = x + 'px';
            menu.style.top = Math.max(8, y) + 'px';
        }
        function focusMenu() {
            positionMenu();
            search.focus({preventScroll: true});
        }
        function closeMenu() {
            if (nativePopover) menu.hidePopover();
            else dismissFallback();
            trigger.focus();
        }
        if (nativePopover) {
            menu.addEventListener('beforetoggle', event => {
                if (event.newState === 'open') {
                    const quick = quickFilters[index];
                    prepareMenu(event.source || (document.activeElement === quick ? quick : columnTrigger));
                }
            });
            menu.addEventListener('toggle', event => {
                if (event.newState === 'open') focusMenu();
            });
        } else {
            menu.removeAttribute('popover');
            document.body.append(menu);
            for (const button of [columnTrigger, quickFilters[index]].filter(Boolean)) {
                button.setAttribute('aria-controls', menu.id);
                button.setAttribute('aria-expanded', 'false');
                button.addEventListener('click', () => {
                    const closing = fallback?.trigger === button;
                    if (fallback) dismissFallback();
                    if (closing) return;
                    prepareMenu(button);
                    fallback = {menu, trigger};
                    button.setAttribute('aria-expanded', 'true');
                    menu.classList.add('is-open');
                    focusMenu();
                });
            }
        }
        window.addEventListener('resize', positionMenu);
        table.parentElement.addEventListener('scroll', positionMenu);
        window.addEventListener('scroll', positionMenu);
        search.addEventListener('input', () => {
            const query = search.value.trim().toLocaleLowerCase();
            choices.forEach(box => {
                box.parentElement.hidden = !options.get(box.value).label.toLocaleLowerCase().includes(query);
            });
            syncSelectAll();
        });
        all.addEventListener('change', () => {
            choices.filter(box => !box.parentElement.hidden).forEach(box => { box.checked = all.checked; });
        });
        list.addEventListener('change', syncSelectAll);
        menu.querySelector('[popovertargetaction="hide"]').addEventListener('click', closeMenu);
        menu.addEventListener('submit', event => {
            event.preventDefault();
            const selected = new Set(choices.filter(box => box.checked && !box.parentElement.hidden).map(box => box.value));
            if (selected.size === options.size) filters.delete(index);
            else filters.set(index, selected);
            applyFilters();
            closeMenu();
        });
    });
}

document.querySelectorAll('[data-column-table]').forEach(setupColumnTable);
