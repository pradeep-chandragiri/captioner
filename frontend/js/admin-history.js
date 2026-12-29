(() => {
    'use strict';

    const {
        API_BASE,
        USE_MOCK,
        ENDPOINTS
    } = window.APP_CONFIG;

    const $ = id => document.getElementById(id);
    
    const sample = [{
            email: 'student@example.com',
            caption: 'A man is riding a bicycle on a road.',
            created_at: '2026-12-21T16:20:00'
        },
        {
            email: 'user@example.com',
            caption: 'A dog is playing with a ball in the park.',
            created_at: '2026-12-20T11:05:00'
        }
    ];
    let records = [];
    let visible = [];

    const showError = message => {
        $('alert').textContent = message;
        $('alert').classList.remove('d-none');
    };

    const request = async (endpoint, options = {}) => {
        const response = await fetch(API_BASE + endpoint, {
            credentials: 'same-origin',
            ...options
        });
        if (response.status === 401 || response.status === 403) window.location.assign('admin-login.html');
        const data = await response.json().catch(() => ({}));
        if (!response.ok || !data.success) throw new Error(data.message || 'Request failed');
        return data;
    };

    const localDay = date => [date.getFullYear(), date.getMonth() + 1, date.getDate()].map(n => String(n).padStart(2, '0')).join('-');

    const render = () => {
        const term = $('search').value.trim().toLowerCase();
        const from = $('from').value;
        const to = $('to').value;
        visible = records.filter(record => {
            const day = localDay(new Date(record.created_at));
            return `${record.email} ${record.caption}`.toLowerCase().includes(term) && (!from || day >= from) && (!to || day <= to);
        });

        $('rows').replaceChildren(...visible.map(record => {
            const date = new Date(record.created_at);
            const row = document.createElement('tr');
            [
                record.email,
                record.caption,
                date.toLocaleDateString(undefined, {
                    day: 'numeric',
                    month: 'short',
                    year: 'numeric'
                }),
                date.toLocaleTimeString(undefined, {
                    hour: '2-digit',
                    minute: '2-digit'
                })
            ].forEach(value => {
                const cell = document.createElement('td');
                cell.textContent = value;
                row.append(cell);
            });
            return row;
        }));

        $('count').textContent = `${visible.length} ${visible.length === 1 ? 'record' : 'records'}${USE_MOCK ? ' (sample data)' : ''}`;
        $('empty').hidden = visible.length > 0;
        $('export').disabled = !visible.length;
    };

    const csvCell = value => {
        const text = String(value);
        const safe = /^[=+\-@\t\r]/.test(text) ? `'${text}` : text;
        return `"${safe.replace(/"/g, '""')}"`;
    };

    const exportCsv = () => {
        const lines = [
            ['User', 'Caption', 'Created at'], ...visible.map(r => [r.email, r.caption, r.created_at])
        ];
        const csv = lines.map(line => line.map(csvCell).join(',')).join('\r\n');
        const link = document.createElement('a');
        link.href = URL.createObjectURL(new Blob(['\uFEFF', csv], {
            type: 'text/csv;charset=utf-8'
        }));
        link.download = 'caption-history.csv';
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    };

    const load = async () => {
        try {
            records = USE_MOCK ? sample : (await request(ENDPOINTS.adminHistory)).history;
            render();
        } catch {
            showError('History couldn’t be loaded. Refresh to try again.');
        }
    };

    ['search', 'from', 'to'].forEach(id => $(id).addEventListener('input', render));
    $('export').addEventListener('click', exportCsv);

    $('logout').addEventListener('click', async () => {
        if (!USE_MOCK) {
            try {
                await request(ENDPOINTS.logout, {
                    method: 'POST'
                });
            } catch {
                return showError('Log out failed. You’re still logged in.');
            }
        }
        window.location.assign('admin-login.html');
    });

    load();
})();