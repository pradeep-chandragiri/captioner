(() => {
    'use strict';

    const { API_BASE } = window.APP_CONFIG;

    const form = document.getElementById('forgotForm');
    const alertBox = document.getElementById('alertBox');
    const button = form.querySelector('[type="submit"]');
    const emailInput = form.querySelector('[name="email"]');

    const getCsrfToken = () => {
        const match = document.cookie.match(/(?:^|;\s*)csrf_token=([^;]+)/);

        return match ? decodeURIComponent(match[1]) : '';
    };

    const showMessage = (message, type = 'success') => {
        alertBox.className = `alert alert-${type} py-2 small`;
        alertBox.textContent = message;
    };

    form.addEventListener('submit', async event => {
        event.preventDefault();

        alertBox.classList.add('d-none');

        const email = emailInput.value.trim();

        if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
            emailInput.classList.add('is-invalid');
            emailInput.focus();
            return;
        }

        emailInput.classList.remove('is-invalid');

        button.disabled = true;
        button.textContent = 'Sending...';

        try {
            const response = await fetch(
                API_BASE + '/auth/forgot-password', {
                    method: 'POST',
                    credentials: 'same-origin',
                    headers: {
                        'Content-Type': 'application/json',
                        'Accept': 'application/json',
                        'X-CSRF-Token': getCsrfToken()
                    },
                    body: JSON.stringify({
                        email: email.toLowerCase()
                    })
                }
            );

            const data = await response.json().catch(() => ({}));

            if (!response.ok || !data.success) {
                throw new Error(
                    data.message || 'Unable to process your request.'
                );
            }

            form.reset();

            showMessage(
                'If an account exists with that email, a password reset link will be sent.',
                'success'
            );

        } catch (error) {
            showMessage(
                error instanceof TypeError ?
                'Unable to reach the server. Please try again.' :
                error.message,
                'danger'
            );

        } finally {
            button.disabled = false;
            button.textContent = 'Send reset link';
        }
    });

    emailInput.addEventListener('input', () => {
        emailInput.classList.remove('is-invalid');
    });

})();