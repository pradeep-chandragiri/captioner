(() => {
    'use strict';

    const {
        API_BASE,
        ENDPOINTS
    } = window.APP_CONFIG;
    
    const $ = id => document.getElementById(id);

    const names = {
        bleu1: 'BLEU-1',
        bleu4: 'BLEU-4',
        meteor: 'METEOR',
        rougeL: 'ROUGE-L',
        cider: 'CIDEr'
    };

    const element = (tag, text) => {
        const node = document.createElement(tag);

        if (text !== undefined) {
            node.textContent = text;
        }

        return node;
    };

    const score = value => {
        const number = Number(value);

        return value !== null &&
            value !== undefined &&
            Number.isFinite(number) ?
            number.toFixed(2) :
            'N/A';
    };

    const formatDate = value => {
        if (!value) return 'N/A';

        const date = new Date(value.replace(' ', 'T'));

        return Number.isNaN(date.getTime()) ?
            'N/A' :
            date.toLocaleDateString(undefined, {
                day: 'numeric',
                month: 'short',
                year: 'numeric'
            });
    };

    const showAlert = message => {
        $('alert').textContent = message;
        $('alert').classList.remove('d-none');
    };

    const request = async (endpoint, options = {}) => {
        const response = await fetch(API_BASE + endpoint, {
            credentials: 'same-origin',
            ...options
        });

        if (response.status === 401 || response.status === 403) {
            window.location.assign('admin-login.html');
        }

        const data = await response.json().catch(() => ({}));

        if (!response.ok || !data.success) {
            throw new Error(data.message || 'Request failed');
        }

        return data;
    };

    const renderMetrics = metrics => {
        $('metrics').replaceChildren(
            ...Object.entries(names).map(([key, label]) => {
                const card = element('div');

                card.append(
                    element('dt', label),
                    element('dd', score(metrics[key]))
                );

                return card;
            })
        );
    };

    const renderVersions = versions => {
        $('versions').replaceChildren(
            ...versions.map(item => {
                const row = element('tr');

                row.append(
                    element('td', item.version),
                    element('td', score(item.bleu4)),
                    element('td', score(item.meteor)),
                    element('td', score(item.cider)),
                    element('td', formatDate(item.trained_at))
                );

                return row;
            })
        );
    };

    const renderSummary = results => {
        const summary = $('summary');

        if (!summary) return;

        const details = [
            ['Model Version', 'blip-base-custom-v1'],
            ['Evaluation Date', formatDate(results.evaluated_at)],
            [
                'Evaluated Images',
                results.sample_count ?? 'Not recorded'
            ],
            ['Evaluation Metrics', '5']
        ];

        summary.replaceChildren(
            ...details.map(([label, value]) => {
                const item = element('div');

                item.append(
                    element('dt', label),
                    element('dd', String(value))
                );

                return item;
            })
        );
    };

    const load = async () => {
        try {
            const {
                results,
                versions
            } = await request(
                ENDPOINTS.adminPerformance || '/admin/performance'
            );

            renderVersions(versions);

            if (!results) {
                $('note').textContent =
                    'No evaluation available. Run the evaluation command first.';

                $('metrics').replaceChildren();

                if ($('summary')) {
                    $('summary').replaceChildren();
                }

                return;
            }

            $('note').textContent = 'Evaluation completed successfully.';

            renderMetrics(results.metrics);
            renderSummary(results);

        } catch (error) {
            $('note').textContent = '';
            showAlert(
                error.message || 'Performance data could not be loaded.'
            );
        }
    };

    $('logout').addEventListener('click', async () => {
        try {
            await request(ENDPOINTS.logout, {
                method: 'POST'
            });

            window.location.assign('admin-login.html');

        } catch {
            showAlert('Log out failed. You are still logged in.');
        }
    });

    load();
})();