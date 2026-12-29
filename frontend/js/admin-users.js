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
            blocked: false,
            caption_count: 12,
            created_at: '2026-12-18T09:30:00'
        },
        {
            id: 1,
            email: 'user@example.com',
            blocked: true,
            caption_count: 1,
            created_at: '2026-12-01T10:00:00'
        }
    ];
    let users = [];

    const element = (tag, text, className) => {
        const node = document.createElement(tag);
        if (text !== undefined) node.textContent = text;
        if (className) node.className = className;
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

    const confirmAction = (title, text, label) => new Promise(resolve => {
        const dialog = $('dialog');
        $('dialogTitle').textContent = title;
        $('dialogText').textContent = text;
        $('dialogConfirm').textContent = label;
        dialog.returnValue = 'cancel';
        dialog.addEventListener('close', () => resolve(dialog.returnValue === 'confirm'), {
            once: true
        });
        dialog.showModal();
    });

    const toggleBlock = async user => {
        const blocked = !user.blocked;
        const verb = blocked ? 'Block' : 'Unblock';
        const text = blocked ? `${user.email} won’t be able to log in or generate captions.` : `${user.email} will be able to log in again.`;
        if (!await confirmAction(`${verb} this user?`, text, verb)) return;
        if (!USE_MOCK) {
            await request(`${ENDPOINTS.adminUsers}/${encodeURIComponent(user.id)}`, {
                method: 'PATCH',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({
                    blocked
                })
            });
        }
        user.blocked = blocked;
        showAlert('success', `${user.email} ${blocked ? 'blocked' : 'unblocked'}.`);
    };

    const remove = async user => {
        if (!await confirmAction('Delete this user?', `${user.email} and their caption history will be permanently deleted.`, 'Delete')) return;
        if (!USE_MOCK) await request(`${ENDPOINTS.adminUsers}/${encodeURIComponent(user.id)}`, {
            method: 'DELETE'
        });
        users = users.filter(item => item.id !== user.id);
        showAlert('success', `${user.email} deleted.`);
    };

    const actionButton = (label, user, action) => {
        const button = element('button', label, 'btn btn-outline btn-sm');
        button.type = 'button';
        button.setAttribute('aria-label', `${label} ${user.email}`);
        button.addEventListener('click', async () => {
            $('alert').classList.add('d-none');
            button.disabled = true;
            try {
                await action(user);
            } catch (error) {
                showAlert('danger', error instanceof TypeError ? 'Can’t reach the server. Try again.' : error.message);
            }
            render();
        });
        return button;
    };

    const render = () => {
        const term = $('search').value.trim().toLowerCase();
        const status = $('filter').value;
        const matches = users.filter(user => user.email.toLowerCase().includes(term) && (status === 'all' || user.blocked === (status === 'blocked')));

        $('rows').replaceChildren(...matches.map(user => {
            const row = element('tr');
            const state = element('td', user.blocked ? 'Blocked' : 'Active', 'fw-semibold');
            if (user.blocked) state.style.color = 'var(--danger)';
            const joined = new Date(user.created_at).toLocaleDateString(undefined, {
                day: 'numeric',
                month: 'short',
                year: 'numeric'
            });
            const actions = element('td');
            const group = element('div', undefined, 'd-flex gap-2');
            const deleteButton = actionButton('Delete', user, remove);
            deleteButton.style.color = 'var(--danger)';
            group.append(actionButton(user.blocked ? 'Unblock' : 'Block', user, toggleBlock), deleteButton);
            actions.append(group);
            row.append(element('td', user.email), state, element('td', user.caption_count), element('td', joined), actions);
            return row;
        }));

        $('count').textContent = `${matches.length} ${matches.length === 1 ? 'user' : 'users'}${USE_MOCK ? ' (sample data)' : ''}`;
        $('empty').hidden = matches.length > 0;
    };

    const load = async () => {
        try {
            users = USE_MOCK ? sample : (await request(ENDPOINTS.adminUsers)).users;
            render();
        } catch {
            showAlert('danger', 'Users couldn’t be loaded. Refresh to try again.');
        }
    };

    $('search').addEventListener('input', render);
    $('filter').addEventListener('change', render);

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