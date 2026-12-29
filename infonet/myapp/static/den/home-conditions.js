// DOC: home_conditions#editor
for (const form of document.querySelectorAll('[data-rule]')) {
    const add = form.querySelector('[data-add-condition]');
    const rows = [...form.querySelectorAll('[data-condition-row]')];
    if (add) {
        rows.forEach((row, index) => {
            const select = row.querySelector('select');
            row.hidden = index > 0 && !select.value;
            const reflect = () => {
                row.querySelector('[data-choice]').textContent = select.value ? select.selectedOptions[0].text : '';
            };
            select.addEventListener('change', reflect);
            reflect();
        });
        add.hidden = !rows.some(row => row.hidden);
        add.addEventListener('click', () => {
            const next = rows.find(row => row.hidden);
            if (!next) return;
            next.hidden = false;
            next.querySelector('select').focus();
            add.hidden = !rows.some(row => row.hidden);
        });
        const showArrivalNote = () => {
            const trigger = form.elements.trigger.value;
            form.querySelector('[data-arrival-recheck]').hidden =
                !trigger.startsWith('phone:') && !trigger.startsWith('arrival:');
        };
        form.elements.trigger.addEventListener('change', showArrivalNote);
        showArrivalNote();
    }
    const {scene, fade, speaker, chime, channel} = form.elements;
    if (fade) {
        const updateFade = () => {
            const preset = scene.value.startsWith('preset:');
            form.querySelector('[data-preset]').hidden = !preset;
            form.querySelector('[data-fade]').hidden = fade.disabled = preset || !scene.value;
        };
        scene.addEventListener('change', updateFade);
        updateFade();
    }
    if (speaker && chime && channel) {
        const updateChime = () => {
            for (const row of form.querySelectorAll('[data-chime]')) row.hidden = !speaker.value;
            chime.disabled = channel.disabled = !speaker.value;
            if (speaker.value && !chime.value) chime.value = 'welcome';
        };
        speaker.addEventListener('change', updateChime);
        updateChime();
    }
}
