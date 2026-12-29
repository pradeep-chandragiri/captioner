(() => {
    'use strict';

    const {
        API_BASE,
        USE_MOCK,
        ENDPOINTS
    } = window.APP_CONFIG;

    const MAX_BYTES = 5 * 1024 * 1024;
    const TYPES = ['image/jpeg', 'image/png', 'image/webp'];

    const $ = id => document.getElementById(id);

    const fileInput = $('fileInput');
    const dropzone = $('dropzone');
    const preview = $('preview');
    const alertBox = $('alert');
    const generate = $('generate');
    const download = $('download');

    let file = null;
    let version = 0;

    // Model indicator.

    const modelIndicator = document.createElement('p');

    modelIndicator.className = 'text-muted small mt-2';
    modelIndicator.hidden = true;

    $('caption').insertAdjacentElement(
        'afterend',
        modelIndicator
    );

    const showError = message => {
        alertBox.textContent = message;
        alertBox.classList.toggle('d-none', !message);
    };

    const resetResult = () => {
        $('result').hidden = true;
        download.hidden = true;
        $('caption').textContent = '';

        modelIndicator.hidden = true;
        modelIndicator.textContent = '';
    };

    const setBusy = busy => {
        generate.disabled = busy || !file;
        generate.textContent = busy ?
            'Generating…' :
            'Generate caption';
    };

    const selectFile = async selected => {
        if (!selected) return;

        showError('');

        if (!TYPES.includes(selected.type)) {
            return showError('Choose a JPG, PNG or WebP image.');
        }

        if (selected.size > MAX_BYTES) {
            return showError('Choose an image smaller than 5 MB.');
        }

        const current = ++version;
        const url = URL.createObjectURL(selected);
        const probe = new Image();

        probe.src = url;

        try {
            await probe.decode();
        } catch {
            URL.revokeObjectURL(url);

            return showError(
                'This image can’t be opened. Choose another one.'
            );
        }

        if (current !== version) {
            return URL.revokeObjectURL(url);
        }

        if (preview.src) {
            URL.revokeObjectURL(preview.src);
        }

        file = selected;

        preview.src = url;
        preview.hidden = false;

        $('emptyState').hidden = true;

        resetResult();
        setBusy(false);
    };

    // Generate caption and receive its evaluation.

    const requestCaption = async () => {

        if (USE_MOCK) {
            await new Promise(resolve => setTimeout(resolve, 1200));

            return {
                caption: 'A dog is playing with a ball in the park.',
                evaluation: null,
                object_analysis: null,
                image_evaluation: null,
                image_url: null,
                model_type: 'base'
            };
        }

        const body = new FormData();

        body.append('image', file);

        const response = await fetch(
            API_BASE + ENDPOINTS.caption, {
                method: 'POST',
                credentials: 'same-origin',
                body
            }
        );

        if (response.status === 401) {
            window.location.assign('login.html');

            throw new Error('Log in again to continue.');
        }

        const data = await response.json().catch(() => ({}));

        if (!response.ok || !data.success || !data.caption) {
            throw new Error(
                data.message || 'No caption was generated. Try again.'
            );
        }

        return data;
    };

    // Create thumbnail.

    const thumbnail = () => {
        const canvas = document.createElement('canvas');

        canvas.width = canvas.height = 88;

        const side = Math.min(
            preview.naturalWidth,
            preview.naturalHeight
        );

        canvas.getContext('2d').drawImage(
            preview,
            (preview.naturalWidth - side) / 2,
            (preview.naturalHeight - side) / 2,
            side,
            side,
            0,
            0,
            88,
            88
        );

        return canvas.toDataURL('image/jpeg', 0.8);
    };

    // Wrap text for download.

    const wrapText = (context, text, maxWidth) =>
        text.split(/\s+/).reduce((lines, word) => {

            const candidate = lines.length ?
                `${lines[lines.length - 1]} ${word}` :
                word;

            if (
                lines.length &&
                context.measureText(candidate).width <= maxWidth
            ) {
                lines[lines.length - 1] = candidate;
            } else {
                lines.push(word);
            }

            return lines;

        }, []);

    // Download captioned image.

    const downloadResult = async () => {

        const text = $('caption').textContent;

        const scale = Math.min(
            1,
            1600 / Math.max(
                preview.naturalWidth,
                preview.naturalHeight
            )
        );

        const imageWidth = Math.round(
            preview.naturalWidth * scale
        );

        const imageHeight = Math.round(
            preview.naturalHeight * scale
        );

        const width = Math.max(imageWidth, 600);

        const size = Math.round(
            Math.max(24, width * 0.035)
        );

        const font = `500 ${size}px Outfit, sans-serif`;

        await document.fonts.load(font).catch(() => {});

        const canvas = document.createElement('canvas');
        const context = canvas.getContext('2d');

        context.font = font;

        const lines = wrapText(
            context,
            text,
            width - size * 2
        );

        canvas.width = width;

        canvas.height =
            imageHeight + size * 2 + lines.length * size * 1.35;

        context.fillStyle = '#FFFFFF';

        context.fillRect(
            0,
            0,
            canvas.width,
            canvas.height
        );

        context.drawImage(
            preview,
            (width - imageWidth) / 2,
            0,
            imageWidth,
            imageHeight
        );

        context.fillStyle = '#262626';
        context.font = font;
        context.textBaseline = 'top';

        lines.forEach((line, i) => {

            context.fillText(
                line,
                size,
                imageHeight + size + i * size * 1.35
            );

        });

        canvas.toBlob(blob => {

            if (!blob) {
                return showError(
                    'Download failed. Try a smaller image.'
                );
            }

            const link = document.createElement('a');

            link.href = URL.createObjectURL(blob);
            link.download = 'captioned-image.png';

            link.click();

            setTimeout(
                () => URL.revokeObjectURL(link.href),
                1000
            );

        }, 'image/png');
    };

    // File selection.

    fileInput.addEventListener('change', () => {

        selectFile(fileInput.files[0]);

        fileInput.value = '';

    });

    // Drag and drop.

    ['dragenter', 'dragover'].forEach(name => {

        dropzone.addEventListener(name, event => {

            event.preventDefault();

            dropzone.classList.add('dragging');

        });

    });

    ['dragleave', 'drop'].forEach(name => {

        dropzone.addEventListener(name, event => {

            event.preventDefault();

            dropzone.classList.remove('dragging');

        });

    });

    dropzone.addEventListener('drop', event => {

        selectFile(event.dataTransfer.files[0]);

    });

    // Generate caption.

    generate.addEventListener('click', async () => {

        const current = version;

        showError('');
        resetResult();

        setBusy(true);

        try {

            const data = await requestCaption();

            if (current !== version) return;

            const caption = data.caption;
            const modelType = data.model_type;

            $('caption').textContent = caption;

            $('result').hidden = false;
            download.hidden = false;

            // Display actual model type returned by backend.

            if (modelType === 'trained') {

                modelIndicator.textContent =
                    'Model used: Fine-tuned BLIP';

            } else if (modelType === 'base') {

                modelIndicator.textContent =
                    'Model used: Base BLIP';

            } else if (modelType === 'florence') {

                modelIndicator.textContent =
                    'Model used: Florence-2 (More Detailed Caption)';

            } else {

                modelIndicator.textContent =
                    'Model information unavailable';

            }

            modelIndicator.hidden = false;

            // Dispatch caption and image-specific evaluation results.

            document.dispatchEvent(
                new CustomEvent('caption:created', {

                    detail: {
                        caption,
                        modelType,
                        evaluation: data.evaluation,
                        objectAnalysis: data.object_analysis || null,
                        imageEvaluation: data.image_evaluation || null,
                        image: data.image_url || thumbnail(),
                        createdAt: new Date().toISOString()
                    }

                })
            );

        } catch (error) {

            if (current === version) {

                showError(
                    error instanceof TypeError ?
                    'Can’t reach the server. Try again.' :
                    error.message
                );

            }

        } finally {

            setBusy(false);

        }

    });

    download.addEventListener(
        'click',
        downloadResult
    );

    // Logout.

    $('logout').addEventListener('click', async () => {

        if (!USE_MOCK) {

            try {

                const response = await fetch(
                    API_BASE + ENDPOINTS.logout, {
                        method: 'POST',
                        credentials: 'same-origin'
                    }
                );

                if (!response.ok) {
                    return showError(
                        'Log out failed. Try again.'
                    );
                }

            } catch {

                return showError(
                    'Can’t reach the server. You’re still logged in.'
                );

            }

        }

        window.location.assign('login.html');

    });

})();