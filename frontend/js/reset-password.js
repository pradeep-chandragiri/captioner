(() => {
    'use strict';

    const { API_BASE } = window.APP_CONFIG;

    const form = document.getElementById('resetForm');
    const alertBox = document.getElementById('alertBox');
    const button = form.querySelector('[type="submit"]');

    const passwordInput = form.querySelector('[name="password"]');
    const confirmInput = form.querySelector('[name="confirm_password"]');

    const token = new URLSearchParams(
        window.location.search
    ).get('token');

    const getCsrfToken = () => {
        const match = document.cookie.match(
            /(?:^|;\s*)csrf_token=([^;]+)/
        );

        return match ? decodeURIComponent(match[1]) : '';
    };

    const showMessage = (message, type = 'success') => {
        alertBox.className = `alert alert-${type} py-2 small`;
        alertBox.textContent = message;
    };

    const validPassword = password => {
        return (
            password.length >= 8 &&
            password.length <= 128 &&
            /[A-Za-z]/.test(password) &&
            /\d/.test(password)
        );
    };

    if (!token) {
        form.classList.add('d-none');

        showMessage(
            'Invalid password reset link. Please request a new one.',
            'danger'
        );

        return;
    }

    form.addEventListener('submit', async event => {
        event.preventDefault();

        alertBox.classList.add('d-none');

        const password = passwordInput.value;
        const confirmPassword = confirmInput.value;

        passwordInput.classList.remove('is-invalid');
        confirmInput.classList.remove('is-invalid');

        if (!validPassword(password)) {
            passwordInput.classList.add('is-invalid');
            passwordInput.focus();
            return;
        }

        if (password !== confirmPassword) {
            confirmInput.classList.add('is-invalid');
            confirmInput.focus();
            return;
        }

        button.disabled = true;
        button.textContent = 'Resetting...';

        try {
            const response = await fetch(
                API_BASE + '/auth/reset-password', {
                    method: 'POST',
                    credentials: 'same-origin',
                    headers: {
                        'Content-Type': 'application/json',
                        'Accept': 'application/json',
                        'X-CSRF-Token': getCsrfToken()
                    },
                    body: JSON.stringify({
                        token: token,
                        password: password
                    })
                }
            );

            const data = await response.json().catch(() => ({}));

            if (!response.ok || !data.success) {
                throw new Error(
                    data.message || 'Unable to reset your password.'
                );
            }

            form.classList.add('d-none');

            showMessage(
                'Password reset successfully! Redirecting to login...',
                'success'
            );

            setTimeout(() => {
                window.location.assign('login.html');
            }, 2000);

        } catch (error) {
            showMessage(
                error instanceof TypeError ?
                'Unable to reach the server. Please try again.' :
                error.message,
                'danger'
            );

            button.disabled = false;
            button.textContent = 'Reset password';
        }
    });

    passwordInput.addEventListener('input', () => {
        passwordInput.classList.remove('is-invalid');
    });

    confirmInput.addEventListener('input', () => {
        confirmInput.classList.remove('is-invalid');
    });

})();