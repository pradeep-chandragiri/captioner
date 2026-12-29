(() => {
    'use strict';

    const {
        API_BASE,
        USE_MOCK,
        ENDPOINTS
    } = window.APP_CONFIG;

    const $ = id => document.getElementById(id);
    
    let datasets = [{
        id: 1,
        name: 'Flickr8k',
        image_count: 8092,
        caption_count: 40460,
        active: true
    }];

    const element = (tag, text, className) => {
        const node = document.createElement(tag);
        if (text !== undefined) node.textContent = text;
        if (className) node.className = className;
        return node;
    };

    const showAlert = (style, message) => {
        $('alert').className = `alert alert-${style} py-2 small m-0`;
        $('alert').textContent = message;
    };

    const errorText = error => (error instanceof TypeError ? 'Can’t reach the server. Try again.' : error.message);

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

    const path = dataset => `${ENDPOINTS.adminDatasets}/${encodeURIComponent(dataset.id)}`;

    const activate = async dataset => {
        if (!USE_MOCK) {
            await request(path(dataset), {
                method: 'PATCH',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({
                    active: true
                })
            });
        }
        datasets.forEach(item => {
            item.active = item.id === dataset.id;
        });
        showAlert('success', `${dataset.name} is now the active dataset.`);
    };

    const remove = async dataset => {
        const dialog = $('dialog');

        $('dialogText').textContent = `${dataset.name} and its files will be permanently deleted.`;
        
        dialog.returnValue = 'cancel';

        const confirmed = await new Promise(resolve => {
            dialog.addEventListener('close', () => resolve(dialog.returnValue === 'confirm'), {
                once: true
            });
            dialog.showModal();
        });

        if (!confirmed) return;

        if (!USE_MOCK) await request(path(dataset), {
            method: 'DELETE'
        });

        datasets = datasets.filter(item => item.id !== dataset.id);
        showAlert('success', `${dataset.name} deleted.`);
    };

    const actionButton = (label, dataset, action) => {
        const button = element('button', label, 'btn btn-outline btn-sm text-nowrap');
        button.type = 'button';
        button.disabled = dataset.active;
        button.setAttribute('aria-label', `${label}: ${dataset.name}`);
        button.addEventListener('click', async () => {
            $('alert').classList.add('d-none');
            button.disabled = true;
            try {
                await action(dataset);
            } catch (error) {
                showAlert('danger', errorText(error));
            }
            render();
        });
        return button;
    };

    const render = () => {
        $('rows').replaceChildren(...datasets.map(dataset => {
            const row = element('tr');
            const actions = element('td');
            const group = element('div', undefined, 'd-flex gap-2');
            group.append(actionButton('Set active', dataset, activate), actionButton('Delete', dataset, remove));
            actions.append(group);
            row.append(
                element('td', dataset.name),
                element('td', dataset.image_count.toLocaleString()),
                element('td', dataset.caption_count.toLocaleString()),
                element('td', dataset.active ? 'Active' : 'Inactive', 'fw-semibold'),
                actions
            );
            return row;
        }));
        $('empty').hidden = datasets.length > 0;
        $('note').textContent = USE_MOCK ? 'Sample data' : '';
    };

    const load = async () => {
        try {
            if (!USE_MOCK) datasets = (await request(ENDPOINTS.adminDatasets)).datasets;
            render();
        } catch {
            showAlert('danger', 'Datasets couldn’t be loaded. Refresh to try again.');
        }
    };

    $('uploadForm').addEventListener('submit', async event => {
        event.preventDefault();
        const form = event.target;
        const button = $('upload');
        const body = new FormData(form);
        const name = body.get('name').trim();
        if (!name) return showAlert('danger', 'Enter a dataset name.');
        if (!/\.zip$/i.test(body.get('images').name) || !/\.csv$/i.test(body.get('captions').name)) {
            return showAlert('danger', 'Choose a ZIP of images and a TXT or CSV captions file.');
        }
        body.set('name', name);
        button.disabled = true;
        button.textContent = 'Uploading…';
        try {
            const dataset = USE_MOCK ? {
                    id: Date.now(),
                    name,
                    image_count: 0,
                    caption_count: 0,
                    active: false
                } :
                (await request(ENDPOINTS.adminDatasets, {
                    method: 'POST',
                    body
                })).dataset;
            datasets.push(dataset);
            form.reset();
            render();
            showAlert('success', USE_MOCK ? `${name} added (demo mode, files not uploaded).` : `${name} uploaded.`);
        } catch (error) {
            showAlert('danger', errorText(error));
        } finally {
            button.disabled = false;
            button.textContent = 'Upload';
        }
    });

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