(() => {
    'use strict';

    const {
        API_BASE,
        USE_MOCK,
        ENDPOINTS
    } = window.APP_CONFIG;

    const $ = id => document.getElementById(id);
    
    const sample = [{
            id: 2,
            email: 'student@example.com',
            caption: 'A man is riding a bicycle on a road.',
            created_at: '2026-12-21T16:20:00'
        },
        {
            id: 1,
            email: 'user@example.com',
            caption: 'A dog is playing with a ball in the park.',
            created_at: '2026-12-20T11:05:00'
        }
    ];
    const placeholder = '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="3"/><circle cx="8.5" cy="9.5" r="1.5"/><path d="m4 18 5-5 4 4 3-3 4 4"/></svg>';
    const selected = new Set();
    let images = [];

    const element = (tag, className, text) => {
        const node = document.createElement(tag);
        if (className) node.className = className;
        if (text !== undefined) node.textContent = text;
        return node;
    };

    const showAlert = (style, message) => {
        $('alert').className = `alert alert-${style} py-2 small`;
        $('alert').textContent = message;
    };

    const request = async (endpoint, options = {}) => {
        const response = await fetch(API_BASE + endpoint, {
            credentials: 'same-origin',
            ...options
        });
        if (response.status === 401 || response.status === 403) window.location.assign('admin-login.html');
        const data = await response.json().catch(() => ({}));
        if (!response.ok || !data.success) throw new Error(data.message || 'Request failed. Try again.');
        return data;
    };

    const formatDate = value => new Date(value).toLocaleDateString(undefined, {
        day: 'numeric',
        month: 'short',
        year: 'numeric'
    });

    const view = item => {
        const image = $('viewerImage');
        image.hidden = !item.image_url;
        if (item.image_url) image.src = item.image_url;
        else image.removeAttribute('src');
        image.alt = item.caption || 'Uploaded image';
        $('viewerCaption').textContent = item.caption || 'No caption yet';
        $('viewerMeta').textContent = `${item.email}, ${formatDate(item.created_at)}`;
        $('viewer').showModal();
    };

    const confirmDelete = count => new Promise(resolve => {
        const dialog = $('dialog');
        $('dialogTitle').textContent = count === 1 ? 'Delete this image?' : `Delete ${count} images?`;
        dialog.returnValue = 'cancel';
        dialog.addEventListener('close', () => resolve(dialog.returnValue === 'confirm'), {
            once: true
        });
        dialog.showModal();
    });

    const remove = async ids => {
        if (!ids.length || !await confirmDelete(ids.length)) return;
        $('alert').classList.add('d-none');
        const results = await Promise.allSettled(ids.map(async id => {
            if (!USE_MOCK) await request(`${ENDPOINTS.adminImages}/${encodeURIComponent(id)}`, {
                method: 'DELETE'
            });
            return id;
        }));
        const deleted = new Set(results.filter(r => r.status === 'fulfilled').map(r => r.value));
        images = images.filter(item => !deleted.has(item.id));
        deleted.forEach(id => selected.delete(id));
        const failed = ids.length - deleted.size;
        showAlert(failed ? 'danger' : 'success', failed ? `${deleted.size} deleted, ${failed} failed. Try again.` : `${deleted.size} deleted.`);
        render();
    };

    const button = (label, name, handler) => {
        const node = element('button', 'btn btn-outline btn-sm flex-fill', label);
        node.type = 'button';
        node.setAttribute('aria-label', `${label} image from ${name}`);
        node.addEventListener('click', handler);
        return node;
    };

    const card = item => {
        const column = element('div', 'col');
        const article = element('article', 'box post h-100');
        const media = element('div', 'post-media overflow-hidden');
        if (item.image_url) {
            const image = element('img', 'w-100 h-100 object-fit-cover');
            image.src = item.image_url;
            image.alt = item.caption || 'Uploaded image';
            image.loading = 'lazy';
            media.append(image);
        } else {
            media.innerHTML = placeholder;
        }

        const body = element('div', 'p-3');
        const label = element('label', 'd-flex align-items-center gap-2 mb-2');
        const check = element('input', 'form-check-input m-0 flex-shrink-0');
        check.type = 'checkbox';
        check.checked = selected.has(item.id);
        check.addEventListener('change', () => {
            selected[check.checked ? 'add' : 'delete'](item.id);
            $('deleteSelected').disabled = !selected.size;
        });
        label.append(check, element('strong', 'text-break', item.email));

        const actions = element('div', 'd-flex gap-2 mt-2');
        const deleteButton = button('Delete', item.email, () => remove([item.id]));
        deleteButton.style.color = 'var(--danger)';
        actions.append(button('View', item.email, () => view(item)), deleteButton);

        body.append(label, element('p', 'mb-1', item.caption || 'No caption yet'), element('span', 'small text-soft', formatDate(item.created_at)), actions);
        article.append(media, body);
        column.append(article);
        return column;
    };

    const render = () => {
        const term = $('search').value.trim().toLowerCase();
        const direction = $('sort').value === 'newest' ? -1 : 1;
        const matches = images
            .filter(item => `${item.email} ${item.caption || ''}`.toLowerCase().includes(term))
            .sort((a, b) => direction * (new Date(a.created_at) - new Date(b.created_at)));
        const visible = new Set(matches.map(item => item.id));
        selected.forEach(id => {
            if (!visible.has(id)) selected.delete(id);
        });

        $('grid').replaceChildren(...matches.map(card));
        $('count').textContent = `${matches.length} ${matches.length === 1 ? 'image' : 'images'}${USE_MOCK ? ' (sample data)' : ''}`;
        $('empty').hidden = matches.length > 0;
        $('deleteSelected').disabled = !selected.size;
    };

    const load = async () => {
        try {
            images = USE_MOCK ? sample : (await request(ENDPOINTS.adminImages)).images;
            render();
        } catch {
            showAlert('danger', 'Images couldn’t be loaded. Refresh to try again.');
        }
    };

    $('search').addEventListener('input', render);
    $('sort').addEventListener('change', render);
    $('deleteSelected').addEventListener('click', () => remove([...selected]));

    $('logout').addEventListener('click', async () => {
        if (!USE_MOCK) {
            try {
                await request(ENDPOINTS.logout, {
                    method: 'POST'
                });
            } catch {
                return showAlert('danger', 'Log out failed. You’re still logged in.');
            }
        }
        window.location.assign('admin-login.html');
    });

    load();
})();