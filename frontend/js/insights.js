(() => {
    'use strict';

    const { API_BASE, ENDPOINTS } = window.APP_CONFIG;
    const $ = id => document.getElementById(id);
    const colors = ['#0a84ff', '#5e5ce6', '#bf5af2', '#ff375f', '#ff9f0a'];
    const metricList = [
        ['caption_word_count', 'Words'],
        ['detected_object_count', 'Detected'],
        ['mentioned_object_count', 'Mentioned'],
        ['unmentioned_object_count', 'Missed'],
        ['object_mention_coverage', 'Coverage']
    ];
    let points = [];

    const element = (tag, text, className) => {
        const node = document.createElement(tag);
        if (text !== undefined) node.textContent = text;
        if (className) node.className = className;
        return node;
    };

    const groupBy = (items, key) => items.reduce((groups, item) => {
        const name = item[key] || 'Unknown';
        groups.set(name, [...(groups.get(name) || []), item]);
        return groups;
    }, new Map());

    const getJson = async endpoint => {
        const response = await fetch(API_BASE + endpoint, {
            credentials: 'same-origin'
        });
        if (response.status === 401) {
            window.location.assign('login.html');
            throw new Error('Authentication required');
        }
        const data = await response.json().catch(() => ({}));
        if (!response.ok || !data.success) throw new Error(data.message || 'Request failed');
        return data;
    };

    const drawChart = () => {
        const chart = $('metricsChart');
        const w = chart.clientWidth,
            h = chart.clientHeight;
        if (!points.length || !w) {
            chart.innerHTML = '';
            return;
        }

        const top = Math.max(1, ...points.filter(p => !p.percent).map(p => p.value));
        const dots = points.map((p, i) => ({
            ...p,
            x: (i + 0.5) * w / points.length,
            y: 50 + (1 - p.value / (p.percent ? 100 : top)) * (h - 90)
        }));
        const line = dots.map((p, i) => {
            if (!i) return `M${p.x} ${p.y}`;
            const q = dots[i - 1],
                mid = (q.x + p.x) / 2;
            return `C${mid} ${q.y} ${mid} ${p.y} ${p.x} ${p.y}`;
        }).join('');
        const first = dots[0],
            last = dots[dots.length - 1];
        const stops = colors.map((c, i) => `<stop offset="${i / 4}" stop-color="${c}"/>`).join('');

        chart.innerHTML = `<svg viewBox="0 0 ${w} ${h}">
      <defs>
        <linearGradient id="hue" gradientUnits="userSpaceOnUse" x1="${first.x}" y1="0" x2="${last.x + 1}" y2="0">${stops}</linearGradient>
        <linearGradient id="fade" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".55"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
        <mask id="soft" maskUnits="userSpaceOnUse" x="0" y="0" width="${w}" height="${h}"><rect width="${w}" height="${h - 34}" fill="url(#fade)"/></mask>
      </defs>
      <path d="${line}L${last.x} ${h - 34}L${first.x} ${h - 34}Z" fill="url(#hue)" mask="url(#soft)"/>
      <path class="line" d="${line}" fill="none" stroke="url(#hue)" stroke-width="11" stroke-linecap="round"/>
      <path d="${line}" fill="none" stroke="#fff" stroke-opacity=".45" stroke-width="2.5" stroke-linecap="round" transform="translate(0 -2)"/>
      ${dots.map((p, i) => `
        <circle cx="${p.x}" cy="${p.y}" r="8" fill="#fff" stroke="${colors[i]}" stroke-width="4"/>
        <text class="value" x="${p.x}" y="${p.y - 22}" text-anchor="middle">${p.text}</text>
        <text class="name" x="${p.x}" y="${h - 8}" text-anchor="middle">${p.label}</text>`).join('')}
    </svg>`;
    };

    const renderMetrics = evaluation => {
        const list = $('metrics');
        list.replaceChildren();
        points = [];

        if (!evaluation || !evaluation.available) {
            $('metricsNote').textContent = 'Upload a photo to see its results.';
            drawChart();
            return;
        }

        const metrics = evaluation.metrics || {};
        points = metricList.map(([key, label]) => {
            const percent = key === 'object_mention_coverage';
            const found = Number.isFinite(metrics[key]);
            const value = found ? metrics[key] : 0;
            const text = !found ? 'N/A' : percent ? `${Math.round(value)}%` : String(value);
            list.append(element('dt', label), element('dd', text));
            return {
                label,
                value,
                text,
                percent
            };
        });

        $('metricsNote').textContent = evaluation.notice || 'Calculated from the current photo.';
        drawChart();
    };

    const renderMatrix = evaluation => {
        const table = $('matrix');
        table.replaceChildren();

        const matrix = evaluation?.confusion_matrix;
        const objects = evaluation?.available && Array.isArray(matrix?.objects) ? matrix.objects : null;

        if (!objects || !objects.length) {
            const row = element('tr');
            row.append(element('td', objects ? 'No objects were detected in this image.' : 'Upload a photo to see object coverage.'));
            table.append(row);
            return;
        }

        const header = element('tr');
        header.append(...['Object', 'Count', 'In caption'].map(label => element('th', label)));
        table.append(header);

        groupBy(objects, 'object').forEach((group, name) => {
            const mentioned = group.some(item => item.mentioned_in_caption);
            const row = element('tr');
            const status = element('td');
            status.append(element('span', mentioned ? 'Mentioned' : 'Not mentioned', mentioned ? 'badge-match' : 'badge-miss'));
            row.append(element('td', name), element('td', `×${group.length}`), status);
            table.append(row);
        });
    };

    const renderObjectAnalysis = analysis => {
        const note = $('objectNote');
        const list = $('objectList');
        list.replaceChildren();
        $('objectResults').hidden = true;
        note.hidden = false;

        if (!analysis) {
            note.textContent = 'Upload a photo to see detected objects.';
            return;
        }
        if (!analysis.available) {
            note.textContent = analysis.message || 'Object detection is unavailable.';
            return;
        }

        const objects = Array.isArray(analysis.objects) ? analysis.objects : [];
        if (!objects.length) {
            note.textContent = 'No objects were detected in this image.';
            return;
        }

        note.hidden = true;
        $('objectResults').hidden = false;
        $('objectCount').textContent = String(analysis.object_count ?? objects.length);
        groupBy(objects, 'label').forEach((group, name) => {
            list.append(element('div', group.length > 1 ? `${name} ×${group.length}` : name, 'object-item'));
        });
    };

    const historyRow = ({
        caption,
        image,
        createdAt
    }) => {
        const card = element('article', undefined, 'history-card');
        const photo = element(image ? 'img' : 'span', undefined, 'photo');
        if (image) {
            photo.src = image;
            photo.alt = '';
            photo.loading = 'lazy';
        }

        const date = new Date(createdAt);
        const time = element('time', `${date.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })} · ${date.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })}`);
        time.dateTime = createdAt;

        const text = element('p', caption);
        text.title = caption;

        const body = element('div', undefined, 'body');
        body.append(text, time);
        card.append(photo, body);
        return card;
    };

    document.addEventListener('caption:created', event => {
        const data = event.detail;
        $('historyEmpty').hidden = true;
        $('historyBody').prepend(historyRow(data));
        renderMetrics(data.imageEvaluation);
        renderMatrix(data.imageEvaluation);
        renderObjectAnalysis(data.objectAnalysis);
    });

    const loadHistory = async () => {
        try {
            const items = (await getJson(ENDPOINTS.history)).history.map(item => ({
                caption: item.caption,
                image: item.image_url,
                createdAt: item.created_at
            }));
            $('historyBody').replaceChildren(...items.map(historyRow));
            $('historyEmpty').hidden = items.length > 0;
        } catch (error) {
            console.error('History loading error:', error);
            $('historyEmpty').textContent = 'History couldn’t be loaded. Refresh to try again.';
            $('historyEmpty').hidden = false;
        }
    };

    new ResizeObserver(drawChart).observe($('metricsChart'));
    renderMetrics(null);
    renderMatrix(null);
    renderObjectAnalysis(null);
    loadHistory();
})();