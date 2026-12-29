// DOC: security#browser

document.querySelectorAll('.category-edit').forEach(button => {
    button.addEventListener('click', () => {
        document.getElementById('categoryForm').action = button.dataset.url;
        document.getElementById('categoryItem').textContent = button.closest('tr').cells[0].textContent;
        document.getElementById('categoryMethod').textContent = button.dataset.classification;
        document.getElementById('correctAisle').value = button.dataset.category;
        DenModal.open(document.getElementById('categoryModal'), button);
        document.getElementById('correctAisle').focus();
    });
});

document.querySelectorAll('.remove-item-btn').forEach(btn => {
    btn.addEventListener('click', async function() {
        const url = this.dataset.url;
        const row = this.closest('tr');
        const table = row.closest('table');
        this.disabled = true;

        try {
            const response = await fetch(url, {
                method: 'POST',
                headers: { 'X-CSRFToken': getCookie('csrftoken') }
            });
            if (!response.ok) throw new Error('Remove failed');
            row.remove();
            const remaining = table.tBodies[0].rows.length;
            if (remaining === 0) {
                window.location.reload();
                return;
            }
            table.dispatchEvent(new CustomEvent('row-removed', {detail: row}));
            document.querySelector('.item-count').textContent = remaining + (remaining === 1 ? ' item' : ' items');
        } catch (error) {
            this.disabled = false;
            alert('Could not remove the item. Wait a moment and try again.');
        }
    });
});


document.querySelectorAll('[data-export-url]').forEach(button => {
    button.addEventListener('click', async function() {
        const clear = this.hasAttribute('data-clear-after-export');
        if (clear && !confirm('Download the PDF and clear all items from your shopping list?')) return;
        const original = this.textContent;
        this.disabled = true;
        this.textContent = 'Preparing PDF…';
        try {
            await postDownload(this.dataset.exportUrl, { reloadAfter: clear, fallbackName: 'shopping_list.pdf' });
        } catch (err) {
            alert(clear ? 'Export failed. Refresh the list before retrying.' : 'Export failed. Please try again.');
        } finally {
            this.disabled = false;
            this.textContent = original;
        }
    });
});
