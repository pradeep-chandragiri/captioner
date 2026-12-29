(() => {
    'use strict';

    const {
        API_BASE,
        USE_MOCK,
        ENDPOINTS
    } = window.APP_CONFIG;
    
    const $ = id => document.getElementById(id);

    const TRAINING_ENDPOINT = '/admin/training/jobs';
    const PREFLIGHT_ENDPOINT = '/admin/training/preflight';

    const names = {
        users: 'Registered users',
        images: 'Uploaded images',
        captions: 'Captions generated'
    };

    let datasets = [];
    let trainingReady = false;
    let refreshInProgress = false;

    const element = (tag, text) => {
        const node = document.createElement(tag);

        if (text !== undefined) {
            node.textContent = text;
        }

        return node;
    };

    const showError = message => {
        $('alert').textContent = message;
        $('alert').classList.remove('d-none');
    };

    const clearError = () => {
        $('alert').classList.add('d-none');
        $('alert').textContent = '';
    };

    const request = async (endpoint, options = {}) => {
        const response = await fetch(API_BASE + endpoint, {
            credentials: 'same-origin',
            ...options
        });

        const data = await response.json().catch(() => ({}));

        if (response.status === 401 || response.status === 403) {
            window.location.assign('admin-login.html');
            throw new Error('Administrator authentication required.');
        }

        if (!response.ok || !data.success) {
            throw new Error(data.message || 'Request failed.');
        }

        return data;
    };

    // --------------------------------------------------
    // OVERVIEW
    // --------------------------------------------------

    const renderStats = stats => {
        $('stats').replaceChildren(
            ...Object.entries(names).map(([key, label]) => {
                const card = element('div');

                card.append(
                    element('dt', label),
                    element('dd', stats[key] ?? 0)
                );

                return card;
            })
        );
    };

    const renderCaptions = captions => {
        $('captions').replaceChildren();

        if (!captions.length) {
            const row = element('tr');
            const cell = element('td', 'No captions generated yet.');

            cell.colSpan = 3;
            row.append(cell);
            $('captions').append(row);
            return;
        }

        $('captions').replaceChildren(
            ...captions.map(item => {
                const row = element('tr');
                const date = new Date(item.created_at);

                row.append(
                    element('td', item.email),
                    element('td', item.caption),
                    element(
                        'td',
                        Number.isNaN(date.getTime()) ?
                        'N/A' :
                        date.toLocaleDateString(undefined, {
                            day: 'numeric',
                            month: 'short',
                            year: 'numeric'
                        })
                    )
                );

                return row;
            })
        );
    };

    const load = async () => {
        try {
            const data = await request(ENDPOINTS.adminOverview);

            $('note').textContent = '';

            renderStats(data.stats);
            renderCaptions(data.recent_captions || []);

        } catch (error) {
            console.error('Admin overview error:', error);
            showError(error.message || 'Overview could not be loaded.');
        }
    };

    // --------------------------------------------------
    // HARDWARE READINESS
    // --------------------------------------------------

    const formatMemory = value => {
        if (value === null || value === undefined) {
            return 'N/A';
        }

        return `${value} GB`;
    };

    const updateStartButtons = () => {
        document.querySelectorAll('[data-start-job]').forEach(button => {
            button.disabled = !trainingReady;

            button.title = trainingReady ?
                'Start this training job' :
                'Training cannot start because hardware is not ready.';
        });
    };

    const renderHardware = data => {
        const hardware = data.hardware || {};
        const training = data.training || {};

        trainingReady = Boolean(training.ready);

        $('cudaStatus').textContent =
            hardware.cuda_available ? 'Available' : 'Unavailable';

        $('gpuName').textContent =
            hardware.gpu_name || 'No GPU detected';

        $('gpuMemory').textContent =
            hardware.cuda_available ?
            `${formatMemory(hardware.free_memory_gb)} free / ${formatMemory(hardware.total_memory_gb)} total` :
            'N/A';

        const status = $('hardwareStatus');

        status.textContent = trainingReady ?
            'Ready' :
            'Not Ready';

        status.className = trainingReady ?
            'badge bg-success' :
            'badge bg-danger';

        $('hardwareMessage').textContent =
            training.message || 'Hardware status unavailable.';

        updateStartButtons();
    };

    const loadHardware = async () => {
        try {
            const data = await request(PREFLIGHT_ENDPOINT);

            renderHardware(data);

        } catch (error) {
            console.error('Hardware preflight error:', error);

            trainingReady = false;

            $('hardwareStatus').textContent = 'Check Failed';
            $('hardwareStatus').className = 'badge bg-warning text-dark';

            $('cudaStatus').textContent = 'Unknown';
            $('gpuName').textContent = 'Unavailable';
            $('gpuMemory').textContent = 'Unavailable';

            $('hardwareMessage').textContent = error.message;

            updateStartButtons();
        }
    };

    // --------------------------------------------------
    // DATASETS
    // --------------------------------------------------

    const loadDatasets = async () => {
        const data = await request(ENDPOINTS.adminDatasets);

        datasets = data.datasets || [];

        const select = $('trainingDataset');
        const previousValue = select.value;

        select.replaceChildren();

        const placeholder = element('option', 'Select a dataset');
        placeholder.value = '';
        select.append(placeholder);

        datasets.forEach(dataset => {
            const option = element(
                'option',
                `${dataset.name} (${dataset.image_count} images, ${dataset.caption_count} captions)`
            );

            option.value = dataset.id;
            select.append(option);
        });

        if (datasets.some(item => String(item.id) === previousValue)) {
            select.value = previousValue;
        }

        if (!datasets.length) {
            placeholder.textContent = 'No datasets available';
        }
    };

    // --------------------------------------------------
    // TRAINING JOBS
    // --------------------------------------------------

    const formatLoss = value => {
        if (value === null || value === undefined) {
            return '—';
        }

        const number = Number(value);

        return Number.isFinite(number) ?
            number.toFixed(4) :
            '—';
    };

    const renderStatus = status => {
        const badge = element('span', status);

        const classes = {
            queued: 'bg-secondary',
            running: 'bg-primary',
            completed: 'bg-success',
            failed: 'bg-danger',
            cancelled: 'bg-warning text-dark'
        };

        badge.className =
            `badge ${classes[status] || 'bg-secondary'}`;

        return badge;
    };

    const renderJobs = jobs => {
        const tbody = $('trainingJobs');

        tbody.replaceChildren();

        if (!jobs.length) {
            const row = element('tr');
            const cell = element('td', 'No training jobs found.');

            cell.colSpan = 8;
            cell.className = 'text-center';

            row.append(cell);
            tbody.append(row);

            return;
        }

        const datasetNames = new Map(
            datasets.map(dataset => [
                String(dataset.id),
                dataset.name
            ])
        );

        jobs.forEach(job => {
            const row = element('tr');

            const datasetName =
                datasetNames.get(String(job.dataset_id)) ||
                `Dataset #${job.dataset_id}`;

            const progress = Math.min(
                100,
                Math.max(0, Number(job.progress) || 0)
            );

            const progressCell = element('td');

            const progressBar = element('div');
            progressBar.className = 'progress';
            progressBar.style.minWidth = '90px';
            progressBar.style.height = '8px';

            const progressFill = element('div');
            progressFill.className = 'progress-bar';
            progressFill.style.width = `${progress}%`;
            progressFill.setAttribute('role', 'progressbar');
            progressFill.setAttribute('aria-valuenow', String(progress));
            progressFill.setAttribute('aria-valuemin', '0');
            progressFill.setAttribute('aria-valuemax', '100');

            progressBar.append(progressFill);

            progressCell.append(
                progressBar,
                element('small', `${progress}%`)
            );

            const actionCell = element('td');

            if (job.status === 'queued') {
                const startButton = element('button', 'Start');

                startButton.type = 'button';
                startButton.className = 'btn btn-sm btn-outline-primary me-1';
                startButton.dataset.startJob = job.id;
                startButton.disabled = !trainingReady;

                startButton.title = trainingReady ?
                    'Start this training job' :
                    'Training cannot start because hardware is not ready.';

                const cancelButton = element('button', 'Cancel');

                cancelButton.type = 'button';
                cancelButton.className = 'btn btn-sm btn-outline-danger';
                cancelButton.dataset.cancelJob = job.id;

                actionCell.append(startButton, cancelButton);

            } else {
                actionCell.textContent = '—';
            }

            row.append(
                element('td', job.id),
                element('td', datasetName),
                element('td'),
                progressCell,
                element(
                    'td',
                    `${job.current_epoch || 0}/${job.total_epochs || 0}`
                ),
                element('td', formatLoss(job.training_loss)),
                element('td', formatLoss(job.validation_loss)),
                actionCell
            );

            row.children[2].append(renderStatus(job.status));

            tbody.append(row);
        });

        updateStartButtons();
    };

    const loadTrainingJobs = async () => {
        const data = await request(TRAINING_ENDPOINT);

        renderJobs(data.jobs || []);
    };

    const loadTraining = async () => {
        try {
            await Promise.all([
                loadDatasets(),
                loadTrainingJobs()
            ]);

        } catch (error) {
            console.error('Training data error:', error);
            showError(error.message || 'Training data could not be loaded.');
        }
    };

    // --------------------------------------------------
    // CREATE TRAINING JOB
    // --------------------------------------------------

    const createTrainingJob = async () => {
        const datasetId = $('trainingDataset').value;
        const epochs = Number($('trainingEpochs').value);

        if (!datasetId) {
            showError('Please select a dataset.');
            return;
        }

        if (!Number.isInteger(epochs) || epochs < 1 || epochs > 20) {
            showError('Epochs must be between 1 and 20.');
            return;
        }

        const button = $('createTraining');

        try {
            clearError();

            button.disabled = true;
            button.textContent = 'Creating...';

            const data = await request(TRAINING_ENDPOINT, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({
                    dataset_id: Number(datasetId),
                    total_epochs: epochs
                })
            });

            $('note').textContent =
                `Training job #${data.job.id} created successfully.`;

            await loadTrainingJobs();

        } catch (error) {
            console.error('Create training job error:', error);
            showError(error.message || 'Could not create training job.');

        } finally {
            button.disabled = false;
            button.textContent = 'Create Training Job';
        }
    };

    // --------------------------------------------------
    // START TRAINING JOB
    // --------------------------------------------------

    const startTrainingJob = async jobId => {
        if (!trainingReady) {
            showError('Hardware is not ready. Training cannot start.');
            return;
        }

        if (!window.confirm(`Start training job #${jobId}?`)) {
            return;
        }

        try {
            clearError();

            await request(`${TRAINING_ENDPOINT}/${jobId}/start`, {
                method: 'POST'
            });

            $('note').textContent =
                `Training job #${jobId} started.`;

            await loadTrainingJobs();

        } catch (error) {
            console.error('Start training job error:', error);
            showError(error.message || 'Could not start training job.');

            await loadTrainingJobs();
        }
    };

    // --------------------------------------------------
    // CANCEL TRAINING JOB
    // --------------------------------------------------

    const cancelTrainingJob = async jobId => {
        if (!window.confirm(`Cancel training job #${jobId}?`)) {
            return;
        }

        try {
            clearError();

            await request(`${TRAINING_ENDPOINT}/${jobId}/cancel`, {
                method: 'POST'
            });

            $('note').textContent =
                `Training job #${jobId} cancelled successfully.`;

            await loadTrainingJobs();

        } catch (error) {
            console.error('Cancel training job error:', error);
            showError(error.message || 'Could not cancel training job.');
        }
    };

    // --------------------------------------------------
    // AUTOMATIC TRAINING STATUS REFRESH
    // --------------------------------------------------

    const autoRefreshTraining = async () => {
        if (document.hidden || refreshInProgress) {
            return;
        }

        refreshInProgress = true;

        try {
            await Promise.all([
                loadTrainingJobs(),
                loadHardware()
            ]);

        } catch (error) {
            console.error('Automatic refresh error:', error);

        } finally {
            refreshInProgress = false;
        }
    };

    const refreshTimer = setInterval(
        autoRefreshTraining,
        5000
    );

    window.addEventListener('pagehide', () => {
        clearInterval(refreshTimer);
    });

    // --------------------------------------------------
    // EVENT LISTENERS
    // --------------------------------------------------

    $('createTraining').addEventListener(
        'click',
        createTrainingJob
    );

    $('refreshTraining').addEventListener('click', async () => {
        clearError();

        await Promise.all([
            loadTraining(),
            loadHardware()
        ]);
    });

    $('trainingJobs').addEventListener('click', event => {
        const startButton = event.target.closest('[data-start-job]');
        const cancelButton = event.target.closest('[data-cancel-job]');

        if (startButton) {
            startTrainingJob(startButton.dataset.startJob);
            return;
        }

        if (cancelButton) {
            cancelTrainingJob(cancelButton.dataset.cancelJob);
        }
    });

    $('logout').addEventListener('click', async () => {
        try {
            if (!USE_MOCK) {
                await request(ENDPOINTS.logout, {
                    method: 'POST'
                });
            }

            window.location.assign('admin-login.html');

        } catch (error) {
            console.error('Admin logout error:', error);
            showError('Log out failed. Please try again.');
        }
    });

    // --------------------------------------------------
    // INITIAL LOAD
    // --------------------------------------------------

    load();
    loadTraining();
    loadHardware();

})();